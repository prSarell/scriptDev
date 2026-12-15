# ------------------------------------------------------------
# shotSub.py
#
# Standalone Maya Shot Submission Tool
# (fork of pbTool — see pipeDev/pbToolDev/pbTool.py — intended to grow
# ShotGrid publish support and eventually replace pbTool)
#
# Features:
# - Separate standalone UI (no tabs)
# - Auto-derives playblast save path from current Maya project
# - Mirrors folder structure from:
#     <project>/scenes/...
#   into:
#     <project>/images/...
# - Saves playblasts to:
#     <project>/images/<scene-relative-folder>/v###
# - Playblasts to a temporary JPEG sequence, burns in, then encodes it
#   straight to an H.264 <scene>.mp4 (via RV's rvio) and deletes the
#   frames -- each v### folder keeps only the mp4 + a <scene>.thumb.jpg
#   still. ShotGrid holds the review movie, so there's no reason to keep
#   a full JPEG sequence on disk. If rvio is missing/fails, the frames are
#   kept instead so the version can still be reviewed/published.
# - Opens the movie in RV after playblast
# - Burn-ins drawn directly onto the frames before encoding:
#     top-left   = frame rate
#     top-middle = scene filename
#     top-right  = frame number
# - Optional keep/delete workflow, plus an auto-prune cap on local versions
#   (local playblasts are disposable -- ShotGrid is the record of truth
#   once a version is published)
# - Uses render resolution from Maya render settings
# - Assumes ONE Maya project per film/show (single cmds.workspace, opened
#   manually by the student and left alone) -- shots/assets are plain
#   subfolders under its scenes/ directory, not separate nested Maya
#   projects. "Which shot is this" is resolved structurally, from where
#   the currently-open scene file sits under scenes/ (see
#   get_scene_relative_folder_from_scenes()/get_scene_folder_path()), not
#   from a per-shot workspace.
# - ShotGrid through the film pipe (2026-12-01, user: bring shotSub in
#   line with Publish; the pipe replaces the old class setup): the Shot or
#   Asset comes from where the scene is saved (<film>\maya\sequences|assets
#   and the film's ShotGrid project in pipeline.json, as Publish finds it),
#   the Department dropdown (Publish and Build's list, starting on the
#   scene's scenes\<dept>\ folder) says which department the submission is
#   from, and its Task is the one Publish uses for that department
#   (publishTool_api.department_task). No Link button, no Project/Shot
#   menus. "Publish Selected Version" hands the Shot/Asset id and Task to
#   shotgridConnect.upload_playblast() (Script API key + sudo_as_login from
#   <Maya userPrefDir>/shotSub_config.json). Who you are on ShotGrid is the
#   pipe's login matched to its sg_rmit_id (shotgridConnect.current_login),
#   never typed into shotSub (user, 2026-12-01).
#
# Shelf button:
# import importlib
# import shotSub
# importlib.reload(shotSub)
# shotSub.show_shotSub()
# ------------------------------------------------------------

from __future__ import print_function

import os
import re
import json
import glob
import shutil
import subprocess
import threading
import time
from datetime import datetime

import maya.cmds as cmds
import maya.mel as mel
import maya.utils

# Qt binding in Maya
QT_AVAILABLE = True
try:
    from PySide6 import QtGui, QtCore, QtWidgets
except Exception:
    try:
        from PySide2 import QtGui, QtCore, QtWidgets
    except Exception:
        QT_AVAILABLE = False
        QtGui = None
        QtCore = None
        QtWidgets = None


class ShotSub(object):
    WINDOW_NAME = "shotSubWindow"
    RV_TAG = "shotSub"

    def __init__(self):
        self.widgets = {}
        self.last_created_version_folder = ""
        self.last_created_files = []
        # Tracks the RV process we launched directly for audio review (bypasses
        # rvpush -- see open_in_rv_with_audio) so the previous one can be closed
        # before opening a new one, instead of piling up windows.
        self.audio_rv_process = None

    # --------------------------------------------------------
    # UI
    # --------------------------------------------------------
    def show(self):
        global _TOOL
        _TOOL = self
        if cmds.window(self.WINDOW_NAME, exists=True):
            cmds.deleteUI(self.WINDOW_NAME)
        # Uploads that finished while Maya was closed (or still going).
        try:
            import publishTool_handoff as handoff
            for job_id, label in handoff.unreported(JOB_KIND):
                _watch(job_id, label)
        except Exception as exc:
            print("shotSub: couldn't look for background uploads: {0}".format(exc))

        cmds.window(
            self.WINDOW_NAME,
            title="shotSub - Playblast Manager",
            sizeable=True,
            widthHeight=(560, 820)
        )

        scroll = cmds.scrollLayout(childResizable=True)
        root = cmds.columnLayout(adj=True, parent=scroll)
        cmds.separator(h=8, style="none")

        cmds.frameLayout(
            label="Output Location",
            collapsable=False,
            marginHeight=8,
            marginWidth=8,
            parent=root
        )
        inner = cmds.columnLayout(adj=True)
        self.widgets["scene_field"] = self._readonly_field("Scene File")
        self.widgets["shot_field"] = self._readonly_field("Shot Folder")
        self.widgets["version_field"] = self._readonly_field("Next Version")
        self.widgets["output_field"] = self._readonly_field("Output Folder")
        self.widgets["resolution_field"] = self._readonly_field("Render Size")

        cmds.separator(h=6, style="none")
        cmds.rowLayout(numberOfColumns=2, adjustableColumn=1, columnWidth2=(180, 180))
        cmds.button(label="Refresh Path Info", h=30, c=lambda *_: self.refresh_ui_state())
        cmds.button(label="Open Output Folder", h=30, c=lambda *_: self.open_output_folder())
        cmds.setParent("..")
        cmds.setParent("..")

        cmds.separator(h=6, style="none")

        # ShotGrid comes from the pipe (user, 2026-12-01: bring shotSub in
        # line with Publish): the shot or asset from where the scene is
        # saved, the department picked here, its Task as Publish uses it.
        cmds.frameLayout(
            label="ShotGrid",
            collapsable=False,
            marginHeight=8,
            marginWidth=8,
            parent=root
        )
        inner = cmds.columnLayout(adj=True)
        self.widgets["target_field"] = self._readonly_field("Shot / Asset")
        cmds.rowLayout(numberOfColumns=2, adjustableColumn=2, columnWidth2=(100, 380))
        cmds.text(label="Department")
        self.widgets["dept_menu"] = cmds.optionMenu(
            annotation="Which department this submission is from (Animation, Lighting...). "
                       "Starts on the department folder the scene is saved in.",
            changeCommand=lambda *_: self.on_department_changed())
        for label, _ in self._departments():
            cmds.menuItem(label=label)
        cmds.setParent("..")
        self.widgets["task_field"] = self._readonly_field("ShotGrid Task")
        cmds.separator(h=6, style="none")
        # Who you are comes from the pipe (your login), not from here (user,
        # 2026-12-01: "I don't want shot sub to define how I get to
        # shotgrid like it use to").
        self.widgets["who_field"] = self._readonly_field("You")
        cmds.setParent("..")
        cmds.setParent("..")

        cmds.separator(h=6, style="none")

        cmds.frameLayout(
            label="Burn-ins",
            collapsable=False,
            marginHeight=8,
            marginWidth=8,
            parent=root
        )
        inner = cmds.columnLayout(adj=True)
        self.widgets["show_fps"] = cmds.checkBox(label="Show Frame Rate", value=True)
        self.widgets["show_scene"] = cmds.checkBox(label="Show Shot / Asset Name", value=True)
        self.widgets["show_frame"] = cmds.checkBox(label="Show Frame Number", value=True)
        self.widgets["show_focal"] = cmds.checkBox(label="Show Focal Length", value=True)
        self.widgets["show_student"] = cmds.checkBox(label="Show Student Name/ID", value=True)
        cmds.setParent("..")
        cmds.setParent("..")

        cmds.separator(h=6, style="none")

        cmds.frameLayout(
            label="File Options",
            collapsable=False,
            marginHeight=8,
            marginWidth=8,
            parent=root
        )
        inner = cmds.columnLayout(adj=True)
        self.widgets["keep_files"] = cmds.checkBox(label="Keep Playblast Files", value=True)
        self.widgets["open_in_rv"] = cmds.checkBox(label="Open in RV", value=True)
        cmds.separator(h=6, style="none")
        auto_prune = self.get_auto_prune_enabled()
        self.widgets["auto_prune"] = cmds.checkBox(
            label="Auto-prune old local versions",
            value=auto_prune,
            changeCommand=lambda checked: self._on_auto_prune_toggled(checked)
        )
        cmds.rowLayout(numberOfColumns=2, adjustableColumn=1, columnWidth2=(200, 60))
        cmds.text(label="Max Local Versions")
        self.widgets["max_versions"] = cmds.intField(
            value=self.get_max_versions_to_keep(),
            minValue=0,
            width=60,
            enable=auto_prune,
            changeCommand=lambda value: self.set_max_versions_to_keep(value)
        )
        cmds.setParent("..")
        cmds.setParent("..")

        cmds.separator(h=6, style="none")

        cmds.frameLayout(
            label="Local Versions",
            collapsable=False,
            marginHeight=8,
            marginWidth=8,
            parent=root
        )
        inner = cmds.columnLayout(adj=True)
        self.widgets["version_list"] = cmds.textScrollList(numberOfRows=6, allowMultiSelection=False)
        cmds.separator(h=6, style="none")
        cmds.button(label="Play Selected in RV", h=26, c=lambda *_: self.play_selected_version_in_rv())
        cmds.separator(h=6, style="none")
        cmds.text(label="Notes (sent with this publish)", align="left")
        self.widgets["publish_notes"] = cmds.scrollField(
            height=50,
            wordWrap=True,
            annotation='e.g. "blocking pass, ignore the left arm" — posted '
                       "to ShotGrid with the selected version."
        )
        cmds.separator(h=6, style="none")
        cmds.button(label="Publish Selected Version", h=30, c=lambda *_: self.publish_selected_version())
        cmds.setParent("..")
        cmds.setParent("..")

        cmds.separator(h=6, style="none")

        cmds.frameLayout(
            label="Actions",
            collapsable=False,
            marginHeight=8,
            marginWidth=8,
            parent=root
        )
        inner = cmds.columnLayout(adj=True)
        cmds.button(label="Create Playblast", h=40, c=lambda *_: self.create_playblast())
        cmds.separator(h=8, style="none")
        cmds.button(label="Delete Last Playblast", h=30, c=lambda *_: self.delete_last_playblast())
        cmds.setParent("..")
        cmds.setParent("..")

        cmds.separator(h=8, style="none")

        self.refresh_ui_state()
        cmds.showWindow(self.WINDOW_NAME)

    def _readonly_field(self, label):
        cmds.rowLayout(numberOfColumns=2, adjustableColumn=2, columnWidth2=(100, 380))
        cmds.text(label=label)
        field = cmds.textField(editable=False)
        cmds.setParent("..")
        return field

    # --------------------------------------------------------
    # Scene / path helpers
    # --------------------------------------------------------
    def get_scene_path(self):
        return cmds.file(q=True, sn=True) or ""

    def ensure_scene_saved(self):
        scene_path = self.get_scene_path()
        if not scene_path:
            raise RuntimeError("Please save the scene before creating a playblast.")
        return scene_path

    def get_scene_name(self):
        return os.path.basename(self.ensure_scene_saved())

    def get_scene_basename_no_ext(self):
        return os.path.splitext(self.get_scene_name())[0]

    # The film pipe's layout: <film>/maya/sequences/<seq>/<shot>/scenes/...
    # and <film>/maya/assets/<type>/<asset>/scenes/...
    _PIPE_NAME_RE = re.compile(r"[\\/](?:sequences|assets)[\\/][^\\/]+[\\/]([^\\/]+)[\\/]scenes[\\/]",
                               re.IGNORECASE)

    def get_burnin_name(self):
        """The shot or asset name for the burn-in, not the file name (user,
        2026-10-28): the shot/asset folder a film pipe scene is in, else the
        scene's file name."""
        match = self._PIPE_NAME_RE.search(self.ensure_scene_saved())
        if match:
            return match.group(1)
        return self.get_scene_basename_no_ext()

    def get_project_root(self):
        root = cmds.workspace(q=True, rootDirectory=True)
        if not root:
            raise RuntimeError("Unable to determine Maya project root.")
        return os.path.normpath(os.path.abspath(root))

    def get_images_root(self):
        images_root = os.path.join(self.get_project_root(), "images")
        if not os.path.isdir(images_root):
            os.makedirs(images_root)
        return images_root

    def get_scenes_root(self):
        project_root = self.get_project_root()
        # cmds.workspace(fileRuleEntry="scene", query=True) raises
        # "Flag 'fileRuleEntry' must be passed a boolean argument when query
        # flag is set" in real Maya (confirmed on 2025) -- a broken Python
        # binding for this flag combo even though the equivalent MEL command
        # works fine, so query through mel.eval instead.
        scene_rule = mel.eval('workspace -q -fileRuleEntry "scene";') or "scenes"
        return os.path.normpath(os.path.join(project_root, scene_rule))

    def get_scene_relative_folder_from_scenes(self):
        """
        Returns the scene directory path relative to the current Maya
        project's own scenes directory (its workspace "scene" file rule,
        normally "scenes") -- not a bare string search for "scenes"
        anywhere in the absolute path, since one Maya project can contain
        several sequence/shot subfolders under scenes/ that would each
        match a naive search.

        Example:
            <project>/scenes/sequence001/shot001/file.ma
        returns:
            sequence001/shot001
        """
        scene_path = os.path.normpath(os.path.abspath(self.ensure_scene_saved()))
        scene_dir = os.path.dirname(scene_path)
        scenes_root = self.get_scenes_root()

        cmp_scene_dir = scene_dir.lower() if cmds.about(nt=True) else scene_dir
        cmp_scenes_root = scenes_root.lower() if cmds.about(nt=True) else scenes_root

        if cmp_scene_dir != cmp_scenes_root and not cmp_scene_dir.startswith(cmp_scenes_root + os.sep):
            raise RuntimeError(
                "Scene is not saved inside the current Maya project's scenes "
                "folder ('{0}'). Save it there before publishing.".format(scenes_root)
            )

        relative = os.path.relpath(scene_dir, scenes_root)
        return "" if relative == "." else relative

    def get_scene_folder_path(self):
        """Absolute path to the current scene's own subfolder inside the
        project's scenes/ directory -- e.g. <project_root>/scenes/
        sequence001/shot001. The link and publish log go in its mirror in
        the project's data folder (get_shot_data_folder()); Jiffy SG's
        per-Shot/Asset "Settings" link maps the folder the same way, which
        is what lets the two tools agree on "which shot is this"
        structurally, from where the scene file actually is, rather than
        either one guessing from names."""
        relative_folder = self.get_scene_relative_folder_from_scenes()
        scenes_root = self.get_scenes_root()
        return os.path.join(scenes_root, relative_folder) if relative_folder else scenes_root

    def get_shot_root(self, create=True):
        images_root = self.get_images_root()
        relative_folder = self.get_scene_relative_folder_from_scenes()

        if relative_folder:
            shot_root = os.path.normpath(os.path.join(images_root, relative_folder))
        else:
            shot_root = images_root

        if create and not os.path.isdir(shot_root):
            os.makedirs(shot_root)

        return shot_root

    def get_existing_version_numbers(self, shot_root):
        version_numbers = []
        if not os.path.isdir(shot_root):
            return version_numbers

        for name in os.listdir(shot_root):
            full_path = os.path.join(shot_root, name)
            if os.path.isdir(full_path):
                match = re.match(r"^v(\d{3})$", name, flags=re.IGNORECASE)
                if match:
                    version_numbers.append(int(match.group(1)))

        return sorted(version_numbers)

    def get_next_version_folder(self, create=False):
        shot_root = self.get_shot_root(create=create)
        existing = self.get_existing_version_numbers(shot_root)
        next_num = existing[-1] + 1 if existing else 1
        version_folder = os.path.join(shot_root, "v{0:03d}".format(next_num))

        if create and not os.path.isdir(version_folder):
            os.makedirs(version_folder)

        return version_folder

    # --------------------------------------------------------
    # Version rotation — mirrors Maya's autosave "number of saves" cap so
    # playblast JPEG sequences don't quietly fill up student drives. Ported
    # from the same feature already shipped in pbTool (mpToolSet/
    # studio4AnimToolset) -- local versions are disposable once ShotGrid is
    # the record of truth for anything actually published.
    # --------------------------------------------------------
    MAX_VERSIONS_OPTIONVAR = "shotSub_maxLocalVersions"
    AUTO_PRUNE_OPTIONVAR = "shotSub_autoPruneEnabled"
    DEFAULT_MAX_VERSIONS = 1

    def get_max_versions_to_keep(self):
        if cmds.optionVar(exists=self.MAX_VERSIONS_OPTIONVAR):
            return cmds.optionVar(q=self.MAX_VERSIONS_OPTIONVAR)
        return self.DEFAULT_MAX_VERSIONS

    def set_max_versions_to_keep(self, value):
        cmds.optionVar(iv=(self.MAX_VERSIONS_OPTIONVAR, max(0, int(value))))

    def get_auto_prune_enabled(self):
        if cmds.optionVar(exists=self.AUTO_PRUNE_OPTIONVAR):
            return bool(cmds.optionVar(q=self.AUTO_PRUNE_OPTIONVAR))
        return True

    def set_auto_prune_enabled(self, enabled):
        cmds.optionVar(iv=(self.AUTO_PRUNE_OPTIONVAR, 1 if enabled else 0))

    def _on_auto_prune_toggled(self, checked):
        self.set_auto_prune_enabled(checked)
        cmds.intField(self.widgets["max_versions"], edit=True, enable=checked)

    def prune_old_versions(self, shot_root, max_versions):
        """
        Delete the oldest version folders in shot_root until at most
        max_versions remain. max_versions <= 0 means unlimited (no-op).

        Deletes unconditionally, regardless of whether a version was ever
        published to ShotGrid (see shotgrid_publish_log.json / decision to
        use a straight rolling window, not gated on publish status) --
        prints a non-blocking warning when a pruned version was never
        published, so the deletion stays visible without being blocked.
        """
        if max_versions <= 0:
            return

        existing = self.get_existing_version_numbers(shot_root)
        excess_count = len(existing) - max_versions
        if excess_count <= 0:
            return

        publish_log = self.read_publish_log()

        for version_num in existing[:excess_count]:
            version_name = "v{0:03d}".format(version_num)
            version_folder = os.path.join(shot_root, version_name)
            if version_name not in publish_log:
                cmds.warning(
                    "shotSub: pruning local version '{0}' that was never "
                    "published to ShotGrid (retention cap is {1}).".format(
                        version_name, max_versions))
            try:
                shutil.rmtree(version_folder)
                print("shotSub: pruned old version {0} (keeping last {1})".format(
                    version_folder, max_versions))
            except Exception as exc:
                cmds.warning("shotSub: could not prune {0} — {1}".format(version_folder, exc))

    def get_playblast_prefix(self, version_folder):
        return os.path.join(version_folder, self.get_scene_basename_no_ext())

    def refresh_ui_state(self):
        scene_path = self.get_scene_path()
        scene_name = os.path.basename(scene_path) if scene_path else "<unsaved scene>"
        shot_folder = "<unsaved scene>"
        next_version = ""
        output_folder = ""
        render_size = ""

        if scene_path:
            try:
                shot_folder = self.get_scene_relative_folder_from_scenes() or "<scenes root>"
                output_folder = self.get_next_version_folder(create=False)
                next_version = os.path.basename(output_folder)
            except Exception as exc:
                shot_folder = "<invalid scenes path>"
                next_version = "<n/a>"
                output_folder = str(exc)

        try:
            width, height = self.get_render_resolution()
            render_size = "{0} x {1}".format(width, height)
        except Exception:
            render_size = "<unable to read render settings>"

        cmds.textField(self.widgets["scene_field"], e=True, text=scene_name)
        cmds.textField(self.widgets["shot_field"], e=True, text=shot_folder)
        cmds.textField(self.widgets["version_field"], e=True, text=next_version)
        cmds.textField(self.widgets["output_field"], e=True, text=output_folder)
        cmds.textField(self.widgets["resolution_field"], e=True, text=render_size)

        place = self.get_place()
        cmds.textField(self.widgets["target_field"], e=True, text=(
            "{0} {1} ({2})".format(place["kind"].title(), place["name"], place["film"]) if place
            else "<save the scene in a pipe shot or asset>"))
        if scene_path != self._dept_for_scene:
            # A new scene starts on the department folder it's saved in.
            self._dept_for_scene = scene_path
            self.set_department(self.scene_department())
        self._show_task()
        cmds.textField(self.widgets["who_field"], e=True, text=self.get_artist_label() or
                       "<the pipe can't tell who you are>")
        self.populate_version_list()

    # --------------------------------------------------------
    # Pipe: shot / asset, department, ShotGrid Task
    # --------------------------------------------------------
    _dept_for_scene = None
    _entity_cache = None

    @staticmethod
    def _api():
        import publishTool_api
        return publishTool_api

    def _departments(self):
        try:
            return list(self._api().DEPARTMENTS)
        except ImportError:
            return [("(install the pipe)", "")]

    def get_place(self):
        """The pipe shot or asset the open scene is saved in, or None."""
        try:
            return self._api().pipe_place(self.get_scene_path())
        except ImportError:
            return None

    def scene_department(self):
        """The department folder the scene is saved in (scenes\\<dept>\\), or
        the first department that fits a shot or an asset."""
        try:
            api = self._api()
            _, rel = api.find_film_folder(self.get_scene_path())
            found = api.scene_department(rel)
        except Exception:
            found = None
        if found:
            return found
        place = self.get_place()
        return "anim" if place and place["kind"] == "shot" else "model"

    def get_department(self):
        """The picked department's code (e.g. "anim")."""
        index = cmds.optionMenu(self.widgets["dept_menu"], q=True, select=True) - 1
        departments = self._departments()
        return departments[index][1] if 0 <= index < len(departments) else ""

    def set_department(self, code):
        for i, (_, dept) in enumerate(self._departments()):
            if dept == code:
                cmds.optionMenu(self.widgets["dept_menu"], e=True, select=i + 1)
                return

    def on_department_changed(self):
        self._show_task()

    def get_task_name(self):
        place = self.get_place()
        if not place:
            return None
        return self._api().department_task(place["kind"], self.get_department())

    def _show_task(self):
        name = self.get_task_name()
        cmds.textField(self.widgets["task_field"], e=True, text=name or (
            "(none for this department: the Version goes on the {0} only)".format(
                self.get_place()["kind"]) if self.get_place() else ""))

    def version_code(self, entity, version_folder):
        """The ShotGrid Version's name: <shot>_<login>_<dept>_sub_v###, like
        Publish's <shot>_<login>_<dept>_v### but marked as a submission, so
        two people's or departments' v003 never share a Version."""
        return "{0}_{1}_{2}_sub_{3}".format(entity["code"], self._api().who(),
                                            self.get_department(),
                                            os.path.basename(os.path.normpath(version_folder)))

    _artist = None

    def get_artist_label(self):
        """"Name (login)" for the burn-in and the window: the pipe's login,
        the name ShotGrid has for it. Asked once per session."""
        if self._artist is None:
            try:
                api = self._api()
                login = api.who()
                name = api.artist_name(login)
                self._artist = "{0} ({1})".format(name, login) if name else login
            except Exception:
                return ""
        return self._artist

    def get_shotgrid_entity(self):
        """The ShotGrid Shot or Asset for the open scene, found as Publish
        finds it (the film's ShotGrid project in pipeline.json, the folder's
        name). Raises with a message the student can act on."""
        place = self.get_place()
        if not place:
            raise RuntimeError("Save the scene in a pipe shot or asset first "
                               "(<film>\\maya\\sequences\\... or ...\\assets\\...).")
        key = (place["folder"],)
        if self._entity_cache and self._entity_cache[0] == key:
            return self._entity_cache[1]
        api = self._api()
        h_root = api.resolve_root(api.get_root(api.H_DRIVE))
        if place["kind"] == "shot":
            import publishTool_camera
            entity = publishTool_camera.find_shotgrid_shot(
                {"film": place["film"], "shot": place["name"]}, h_root)
            entity = dict(entity, type="Shot")
        else:
            entity = dict(api.find_shotgrid_asset(
                {"film": place["film"], "asset": place["name"]}, h_root), type="Asset")
        self._entity_cache = (key, entity)
        return entity

    # --------------------------------------------------------
    # ShotGrid link + publish-log (local marker files only -- no
    # credentials live here, see the module header comment)
    # --------------------------------------------------------
    PUBLISH_LOG_FILENAME = "shotgrid_publish_log.json"
    SHOT_DATA_FOLDER = "shotgrid"

    def get_shot_data_folder(self):
        """Where the link and publish log live: the project's data folder,
        mirroring scenes/ (user, 2026-10-30) -- <project>/scenes/<rel> ->
        <project>/data/shotgrid/<rel>. Still one folder per shot when one
        Maya project covers the whole film (<rel> = sequence001/shot001),
        and per department + artist on the pipe (<rel> = anim/<login>).
        Jiffy SG's per-row link writes to the same place (jiffySG.py's
        _shotgrid_data_folder)."""
        relative_folder = self.get_scene_relative_folder_from_scenes()
        folder = os.path.join(self.get_project_root(), "data", self.SHOT_DATA_FOLDER)
        return os.path.join(folder, relative_folder) if relative_folder else folder

    def _shot_data_file(self, name):
        """The path of a link/log file, creating its folder. One left in the
        scene's own scenes/ subfolder by an earlier shotSub (or Jiffy SG) is
        copied across the first time, so existing links keep working."""
        folder = self.get_shot_data_folder()
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            old = os.path.join(self.get_scene_folder_path(), name)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            if os.path.isfile(old):
                shutil.copy2(old, path)
        return path

    def get_publish_log_path(self):
        # Per shot (the shot data folder) -- a single
        # project-wide log would collide version names (e.g. "v001") across
        # every shot in the film, mislabeling other shots' versions as
        # published/pruneable.
        return self._shot_data_file(self.PUBLISH_LOG_FILENAME)

    def read_publish_log(self):
        try:
            path = self.get_publish_log_path()
        except Exception:
            return {}
        if not os.path.isfile(path):
            return {}
        try:
            with open(path, "r") as f:
                return json.load(f)
        except (ValueError, OSError) as exc:
            cmds.warning("shotSub: could not read {0} — {1}".format(path, exc))
            return {}

    def write_publish_log(self, log):
        with open(self.get_publish_log_path(), "w") as f:
            json.dump(log, f, indent=2)

    def mark_version_published(self, version_name, sg_version_id=None):
        record_published(self.get_publish_log_path(), version_name, sg_version_id)

    def is_version_published(self, version_name):
        return version_name in self.read_publish_log()

    def get_local_versions(self):
        """[{"name": "v005", "path": ..., "published": bool}, ...] for the
        current shot's local versions, newest first. [] if the scene is
        unsaved or not inside the current project's scenes folder."""
        try:
            shot_root = self.get_shot_root(create=False)
        except Exception:
            return []

        publish_log = self.read_publish_log()
        versions = []
        for version_num in reversed(self.get_existing_version_numbers(shot_root)):
            name = "v{0:03d}".format(version_num)
            versions.append({
                "name": name,
                "path": os.path.join(shot_root, name),
                "published": name in publish_log,
            })
        return versions

    def populate_version_list(self):
        if "version_list" not in self.widgets:
            return
        cmds.textScrollList(self.widgets["version_list"], e=True, removeAll=True)
        for version in self.get_local_versions():
            label = "{0}  [published]".format(version["name"]) if version["published"] else version["name"]
            cmds.textScrollList(self.widgets["version_list"], e=True, append=label)

    def get_selected_version_folder(self):
        if "version_list" not in self.widgets:
            return None
        selected = cmds.textScrollList(self.widgets["version_list"], q=True, selectItem=True)
        if not selected:
            return None
        version_name = selected[0].split()[0]
        for version in self.get_local_versions():
            if version["name"] == version_name:
                return version["path"]
        return None

    def get_frame_files(self, version_folder):
        """The <name>.####.jpg playblast frames in version_folder -- excludes
        the single <name>.thumb.jpg still. Normally empty once a version's
        movie is encoded; only populated for an rvio-less fallback version
        or one made before shotSub stopped keeping frames."""
        return sorted(
            f for f in glob.glob(os.path.join(version_folder, "*.jpg"))
            if re.search(r"\.\d+\.jpg$", f, flags=re.IGNORECASE)
        )

    def get_version_movie(self, version_folder):
        movies = sorted(glob.glob(os.path.join(version_folder, "*.mp4")))
        return movies[0] if movies else None

    def get_version_thumbnail(self, version_folder):
        thumbs = sorted(glob.glob(os.path.join(version_folder, "*.thumb.jpg")))
        return thumbs[0] if thumbs else None

    def get_version_media(self, version_folder):
        """What RV should load for an arbitrary local version folder: its
        mp4 if there is one, else its JPEG sequence pattern (fallback /
        older versions). Inspects files on disk rather than assuming the
        *current* scene name, so it works for a version left over from a
        since-renamed scene."""
        movie = self.get_version_movie(version_folder)
        if movie:
            return movie
        files = self.get_frame_files(version_folder)
        if not files:
            return None
        match = re.search(r"^(.*)\.\d+\.jpg$", os.path.basename(files[0]), flags=re.IGNORECASE)
        return os.path.join(version_folder, match.group(1)) + ".#.jpg" if match else None

    # --------------------------------------------------------
    # Camera / viewport helpers
    # --------------------------------------------------------
    def get_active_model_panel(self):
        panel = cmds.getPanel(withFocus=True)
        if panel and cmds.getPanel(typeOf=panel) == "modelPanel":
            return panel

        visible_panels = cmds.getPanel(vis=True) or []
        for panel_name in visible_panels:
            if cmds.getPanel(typeOf=panel_name) == "modelPanel":
                return panel_name

        raise RuntimeError("Unable to determine an active model panel.")

    def get_render_resolution(self):
        width = cmds.getAttr("defaultResolution.width")
        height = cmds.getAttr("defaultResolution.height")

        width = max(64, int(width))
        height = max(64, int(height))

        return [width, height]

    # --------------------------------------------------------
    # Frame / playback helpers
    # --------------------------------------------------------
    def get_frame_rate_label(self):
        unit = cmds.currentUnit(q=True, time=True)
        mapping = {
            "game": "15 fps",
            "film": "24 fps",
            "pal": "25 fps",
            "ntsc": "30 fps",
            "show": "48 fps",
            "palf": "50 fps",
            "ntscf": "60 fps",
        }

        if unit in mapping:
            return mapping[unit]

        if unit.lower().endswith("fps"):
            return unit.lower()

        return unit

    def get_frame_range(self):
        start = int(round(cmds.playbackOptions(q=True, minTime=True)))
        end = int(round(cmds.playbackOptions(q=True, maxTime=True)))
        return start, end

    def get_scene_audio_info(self):
        """
        Returns (audio_file_path, offset_frames) for the audio node currently
        shown on Maya's time slider -- Maya's own concept of "the reference
        audio for this scene" -- or (None, 0) if no audio is set there.
        """
        try:
            time_control = mel.eval("$tmpVar=$gPlayBackSlider")
            audio_node = cmds.timeControl(time_control, query=True, sound=True)
        except Exception:
            return None, 0

        if not audio_node:
            return None, 0

        filename = cmds.getAttr(audio_node + ".filename")
        if not filename or not os.path.isfile(filename):
            return None, 0

        offset = cmds.getAttr(audio_node + ".offset")
        return filename, offset

    def get_fps_value(self):
        return mel.eval("currentTimeUnitToFPS")

    def get_scene_audio_for_encode(self, start_frame):
        """(audio_path, offset_seconds) to mux into the review movie, or
        (None, 0.0). Same offset math open_in_rv_with_audio() uses for RV's
        -ao flag: the sound node's offset is the frame its audio starts on."""
        audio_path, audio_offset = self.get_scene_audio_info()
        if not audio_path:
            return None, 0.0
        return audio_path, (audio_offset - start_frame) / self.get_fps_value()

    # --------------------------------------------------------
    # Burn-in drawing
    # --------------------------------------------------------
    def _parse_frame_number_from_file(self, filepath):
        basename = os.path.basename(filepath)
        match = re.search(r"\.(\d+)\.jpg$", basename, flags=re.IGNORECASE)
        if match:
            return match.group(1)
        return ""

    def _draw_text_block(self, painter, rect, text, alignment):
        if not text:
            return

        shadow_pen = QtGui.QPen(QtGui.QColor(0, 0, 0, 180))
        painter.setPen(shadow_pen)
        shadow_rect = QtCore.QRect(rect)
        shadow_rect.translate(2, 2)
        painter.drawText(shadow_rect, alignment, text)

        main_pen = QtGui.QPen(QtGui.QColor(255, 255, 255, 230))
        painter.setPen(main_pen)
        painter.drawText(rect, alignment, text)

    def apply_burnins_to_sequence(self, files):
        if not files:
            return

        if not QT_AVAILABLE:
            cmds.warning("Qt image tools are unavailable. Playblast was created without burn-ins.")
            return

        show_fps = cmds.checkBox(self.widgets["show_fps"], q=True, value=True)
        show_scene = cmds.checkBox(self.widgets["show_scene"], q=True, value=True)
        show_frame = cmds.checkBox(self.widgets["show_frame"], q=True, value=True)
        show_focal = cmds.checkBox(self.widgets["show_focal"], q=True, value=True)
        show_student = cmds.checkBox(self.widgets["show_student"], q=True, value=True)

        fps_text = self.get_frame_rate_label() if show_fps else ""
        scene_text = self.get_burnin_name() if show_scene else ""

        # Name (login), from the pipe and ShotGrid; never a prompt.
        student_text = self.get_artist_label() if show_student else ""

        render_width, render_height = self.get_render_resolution()
        render_aspect = float(render_width) / float(render_height)

        target_aspect = render_aspect
        focal_text = ""
        try:
            panel = self.get_active_model_panel()
            cam = cmds.modelEditor(panel, q=True, camera=True)

            if cmds.objectType(cam) == "transform":
                shapes = cmds.listRelatives(cam, shapes=True, fullPath=True) or []
                cam_shapes = [s for s in shapes if cmds.nodeType(s) == "camera"]
                if cam_shapes:
                    cam = cam_shapes[0]

            if cmds.nodeType(cam) == "camera":
                h_ap = cmds.getAttr(cam + ".horizontalFilmAperture")
                v_ap = cmds.getAttr(cam + ".verticalFilmAperture")
                if v_ap and v_ap != 0:
                    target_aspect = float(h_ap) / float(v_ap)
                if show_focal:
                    fl = cmds.getAttr(cam + ".focalLength")
                    focal_text = "{0:.0f}mm".format(fl)
        except Exception:
            pass

        for filepath in files:
            image = QtGui.QImage(filepath)
            if image.isNull():
                continue

            painter = QtGui.QPainter(image)
            painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
            painter.setRenderHint(QtGui.QPainter.TextAntialiasing, True)

            width = image.width()
            height = image.height()
            image_aspect = float(width) / float(height)

            if image_aspect > target_aspect:
                active_height = height
                active_width = int(round(height * target_aspect))
                active_x = int(round((width - active_width) * 0.5))
                active_y = 0
            else:
                active_width = width
                active_height = int(round(width / target_aspect))
                active_x = 0
                active_y = int(round((height - active_height) * 0.5))

            font_size = max(12, int(active_height * 0.022))
            margin_x = max(36, int(active_width * 0.04))
            text_height = max(34, int(active_height * 0.055))
            top_inset = active_y + max(28, int(active_height * 0.04))
            bottom_inset = active_y + active_height - max(28, int(active_height * 0.04)) - text_height

            font = QtGui.QFont("Arial", font_size)
            font.setBold(True)
            painter.setFont(font)

            frame_text = self._parse_frame_number_from_file(filepath) if show_frame else ""

            left_rect = QtCore.QRect(
                active_x + margin_x,
                top_inset,
                int(active_width * 0.25) - margin_x,
                text_height
            )

            center_rect = QtCore.QRect(
                active_x + int(active_width * 0.25),
                top_inset,
                int(active_width * 0.50),
                text_height
            )

            right_rect = QtCore.QRect(
                active_x + int(active_width * 0.75),
                top_inset,
                int(active_width * 0.25) - margin_x,
                text_height
            )

            self._draw_text_block(
                painter,
                left_rect,
                fps_text,
                int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            )

            self._draw_text_block(
                painter,
                center_rect,
                scene_text,
                int(QtCore.Qt.AlignHCenter | QtCore.Qt.AlignVCenter)
            )

            self._draw_text_block(
                painter,
                right_rect,
                frame_text,
                int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            )

            bottom_left_rect = QtCore.QRect(
                active_x + margin_x,
                bottom_inset,
                int(active_width * 0.25) - margin_x,
                text_height
            )
            self._draw_text_block(
                painter,
                bottom_left_rect,
                focal_text,
                int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            )

            # Bottom-right (unused by any other burn-in): the artist
            # (get_artist_label()).
            bottom_right_rect = QtCore.QRect(
                active_x + int(active_width * 0.75),
                bottom_inset,
                int(active_width * 0.25) - margin_x,
                text_height
            )
            self._draw_text_block(
                painter,
                bottom_right_rect,
                student_text,
                # TextDontClip -- "Name (ID)" is routinely longer than this
                # quarter-width band (sized for short strings like "50mm"/
                # frame numbers) fits; without it, Qt's default rect-clipping
                # silently drops the name and leaves only the right-anchored
                # ID visible.
                int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter | QtCore.Qt.TextDontClip)
            )

            painter.end()
            image.save(filepath, "JPG", quality=95)

    # --------------------------------------------------------
    # RV
    # --------------------------------------------------------
    def _rv_install_roots_from_registry(self):
        """
        Reads InstallLocation from the Windows Uninstall registry for any
        RV / Shotgun / ShotGrid / Flow Production Tracking entry. Install
        paths and version-folder names vary by machine/imaging, but the
        installer always registers the real path here.
        """
        try:
            import winreg
        except ImportError:
            return []

        hives_and_keys = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]

        roots = []
        for hive, key_path in hives_and_keys:
            try:
                key = winreg.OpenKey(hive, key_path)
            except OSError:
                continue

            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    subkey = winreg.OpenKey(key, winreg.EnumKey(key, i))
                    display_name = winreg.QueryValueEx(subkey, "DisplayName")[0]
                    if re.search(r"\bRV\b|Shotgun|ShotGrid|Flow Production Tracking", display_name, re.IGNORECASE):
                        install_location = winreg.QueryValueEx(subkey, "InstallLocation")[0]
                        if install_location:
                            roots.append(install_location)
                except OSError:
                    continue

        return roots

    def find_rv_executable(self, exe_name):
        """
        Locates an RV binary by name (e.g. "rvpush" or "rv"). Checks, in order:
        the SHOTSUB_RV_HOME env var override, PATH, the Windows registry
        install location, then common Autodesk/Shotgun RV install locations
        on Windows and Mac. Returns the highest version found.
        """
        env_home = os.environ.get("SHOTSUB_RV_HOME")
        if env_home:
            for candidate in (
                os.path.join(env_home, exe_name + ".exe"),
                os.path.join(env_home, "bin", exe_name + ".exe"),
                os.path.join(env_home, exe_name),
                os.path.join(env_home, "bin", exe_name),
            ):
                if os.path.isfile(candidate):
                    return candidate
            cmds.warning("SHOTSUB_RV_HOME is set to '{0}' but no {1} was found there.".format(env_home, exe_name))

        found = shutil.which(exe_name)
        if found:
            return found

        candidates = []

        if cmds.about(nt=True):
            for install_root in self._rv_install_roots_from_registry():
                for candidate in (
                    os.path.join(install_root, exe_name + ".exe"),
                    os.path.join(install_root, "bin", exe_name + ".exe"),
                ):
                    if os.path.isfile(candidate):
                        candidates.append(candidate)

            search_globs = [
                r"C:\Program Files\Autodesk\RV-*\bin\{0}.exe".format(exe_name),
                r"C:\Program Files\Shotgun\RV-*\bin\{0}.exe".format(exe_name),
                r"C:\Program Files\ShotGrid\RV-*\bin\{0}.exe".format(exe_name),
            ]
        elif cmds.about(mac=True):
            search_globs = [
                "/Applications/RV*.app/Contents/MacOS/{0}".format(exe_name),
                "/Applications/Autodesk/RV-*.app/Contents/MacOS/{0}".format(exe_name),
                "/Applications/Shotgun/RV*.app/Contents/MacOS/{0}".format(exe_name),
                os.path.expanduser("~/Applications/RV*.app/Contents/MacOS/{0}".format(exe_name)),
            ]
        else:
            search_globs = [
                "/usr/bin/{0}".format(exe_name),
                "/usr/local/bin/{0}".format(exe_name),
            ]

        for pattern in search_globs:
            candidates.extend(glob.glob(pattern))

        if not candidates:
            return ""

        def version_key(path):
            match = re.search(r"RV-([\d.]+)", path)
            if not match:
                return (0,)
            return tuple(int(part) for part in match.group(1).split("."))

        candidates.sort(key=version_key)
        return candidates[-1]

    def open_in_rv(self, media):
        """media is a movie path or a "<prefix>.#.jpg" sequence pattern
        (see get_version_media())."""
        rvpush = self.find_rv_executable("rvpush")
        if not rvpush:
            cmds.warning("Could not find RV (rvpush) on this machine. Skipped opening in RV.")
            return

        cmd = [rvpush, "-tag", self.RV_TAG, "set", media]

        # rvpush blocks synchronously while it connects -- if the previous RV under
        # this tag was just closed, that first connect attempt has to time out against
        # the dead session before rvpush falls through to spawning a fresh one, which
        # can take a few seconds. Running that on Maya's main thread freezes the whole
        # UI for the duration (Windows shows it as a ghosted/not-responding window), so
        # the retry loop runs on a background thread instead -- nothing in it touches
        # the Maya API directly, only cmds.warning() marshals back to the main thread.
        thread = threading.Thread(target=self._push_to_rv, args=(cmd,))
        thread.daemon = True
        thread.start()

    def open_in_rv_with_audio(self, media, audio_path, audio_offset, start_frame):
        """
        rvpush's "set" command (used by open_in_rv) does not support RV's
        multi-file source grouping -- confirmed empirically: it silently drops
        the audio and loads the image sequence alone, whether pushed into an
        already-running tagged RV or during a cold start. The only combination
        that actually works is RV's own command-line argv parsing of a bracket
        group (`rv [ seq.#.jpg audio.wav ]`), which only happens at true process
        startup -- so audio playblasts bypass rvpush entirely and launch rv
        directly. That means no in-place window update for this path: the
        previous audio-review RV window (if we started one) is closed first so
        they don't pile up across repeated playblasts.
        """
        rv_exe = self.find_rv_executable("rv")
        if not rv_exe:
            cmds.warning("Could not find RV on this machine. Skipped opening in RV.")
            return

        if self.audio_rv_process is not None and self.audio_rv_process.poll() is None:
            self.audio_rv_process.terminate()

        cmd = [rv_exe, "[", media, audio_path]

        if audio_offset != start_frame:
            fps = self.get_fps_value()
            offset_seconds = (audio_offset - start_frame) / fps
            cmd += ["-ao", str(offset_seconds)]

        cmd += ["]"]

        no_window_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.audio_rv_process = subprocess.Popen(cmd, creationflags=no_window_flags)
        except Exception as exc:
            cmds.warning("Failed to launch RV with audio: {0}".format(exc))

    def _push_to_rv(self, cmd):
        # Maya has no console of its own, so each subprocess.run() below would
        # otherwise flash open a new console window for rvpush -- CREATE_NO_WINDOW
        # stops that (Windows-only flag; harmless no-op value on other platforms).
        no_window_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        # When no tagged RV is running, rvpush's cold start spawns RV but does not
        # forward the media (exit code 15) -- the sequence only loads once that new
        # session's network listener comes up, so retry the push briefly until it does.
        # Only the first attempt is allowed to spawn: exit 15 means "started a new RV",
        # so retrying the same command with spawning still enabled would cold-start a
        # second (and third...) RV every second a slow-starting session takes to bring
        # its listener up. RVPUSH_RV_EXECUTABLE_PATH=none on every retry after the first
        # tells rvpush not to spawn anything -- it just fails to connect (exit 11) until
        # the one RV we already started is ready.
        no_spawn_env = os.environ.copy()
        no_spawn_env["RVPUSH_RV_EXECUTABLE_PATH"] = "none"

        for attempt in range(15):
            spawning_allowed = (attempt == 0)
            env = os.environ if spawning_allowed else no_spawn_env
            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, env=env,
                    creationflags=no_window_flags,
                )
            except Exception as exc:
                self._warn_from_thread("Failed to launch RV: {0}".format(exc))
                return

            if result.returncode == 0:
                return

            if result.returncode == 15 or (result.returncode == 11 and not spawning_allowed):
                time.sleep(1)
                continue

            self._warn_from_thread("Failed to open sequence in RV (rvpush exit {0}): {1}".format(
                result.returncode, (result.stderr or result.stdout or "").strip()
            ))
            return

        self._warn_from_thread("Timed out waiting for a newly-launched RV to accept the playblast sequence.")

    def _warn_from_thread(self, message):
        maya.utils.executeInMainThreadWithResult(lambda: cmds.warning(message))

    # --------------------------------------------------------
    # Playblast
    # --------------------------------------------------------
    def encode_playblast_movie(self, prefix, audio_path=None, audio_offset_seconds=0.0):
        """Encodes <prefix>.####.jpg to an H.264 <prefix>.mp4 via RV's
        rvio. Returns the mp4 path, or None if rvio is missing or the
        encode fails -- the caller keeps the frames in that case.

        Explicit libx264 -- rvio's default .mp4 codec is Motion-JPEG (tagged
        mp4v), which Premiere / DaVinci Resolve on Windows can't import, so
        students couldn't cut ShotGrid downloads into an edit.

        audio_path (the time slider's sound, see get_scene_audio_for_encode)
        is muxed in via an rvio source group -- without it the ShotGrid
        review movie is silent, which breaks lip-sync review. Audio is left
        at rvio's default (16-bit PCM): `-audiocodec aac` fails in rvio
        2025.1 ("non monotonically increasing dts")."""
        self.last_encode_problem = None
        rvio_path = self.find_rv_executable("rvio")
        if not rvio_path:
            return None

        out_path = prefix + ".mp4"
        cmd = [rvio_path] + _rvio_source_args(prefix + ".#.jpg", audio_path, audio_offset_seconds)
        cmd += ["-o", out_path, "-codec", "libx264", "-fps", str(self.get_fps_value())]
        try:
            subprocess.run(
                cmd, capture_output=True, text=True, check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as exc:
            output = (getattr(exc, "stdout", "") or "") + (getattr(exc, "stderr", "") or "")
            sgc = self._quiet_shotgridConnect()
            self.last_encode_problem = (sgc.rvio_problem(output) if sgc and hasattr(sgc, "rvio_problem")
                                        else None) or "RV couldn't make the movie: {0}".format(exc)
            cmds.warning("shotSub: rvio encode failed — {0}".format(exc))
            return None

        return out_path if os.path.isfile(out_path) else None

    def finalize_playblast_frames(self, prefix, files, audio_path=None, audio_offset_seconds=0.0):
        """Turns a freshly burned-in frame sequence into the version's
        movie: encodes the mp4, keeps the middle frame as <prefix>.thumb.jpg
        (ShotGrid Version/Shot thumbnail), then deletes the frames. Returns
        what RV should open -- the mp4, or the sequence pattern if encoding
        wasn't possible (frames are kept so the version stays usable)."""
        movie = self.encode_playblast_movie(prefix, audio_path, audio_offset_seconds)
        if not movie:
            cmds.warning(
                "shotSub: couldn't encode a movie (RV's rvio missing or failed) — "
                "keeping the JPEG frames for this version instead."
            )
            if getattr(self, "last_encode_problem", None):
                cmds.confirmDialog(title="shotSub — no movie", button=["OK"], message=(
                    self.last_encode_problem + "\n\nThe JPEG frames are kept for this version."))
            return prefix + ".#.jpg"

        shutil.copyfile(files[len(files) // 2], prefix + ".thumb.jpg")
        for filepath in files:
            try:
                os.remove(filepath)
            except OSError as exc:
                cmds.warning("shotSub: could not delete frame {0} — {1}".format(filepath, exc))
        return movie

    def _quiet_shotgridConnect(self):
        """shotgridConnect if it's there, without _import_shotgridConnect()'s
        warning (used for optional RV checks)."""
        try:
            import shotgridConnect
            return shotgridConnect
        except ImportError:
            return None

    def rv_ready_or_ask(self):
        """Catch RV not being signed in to ShotGrid *before* playblasting
        (rvio then can't encode, so ShotGrid would get no movie -- found
        2026-10-19 to be why students' reviews had no movies). True to go
        ahead; False if the student chose to sort RV out first."""
        rvio_path = self.find_rv_executable("rvio")
        sgc = self._quiet_shotgridConnect()
        if not (rvio_path and sgc and hasattr(sgc, "check_rvio")):
            return True
        problem = sgc.check_rvio(rvio_path)
        if not problem:
            return True
        answer = cmds.confirmDialog(
            title="shotSub — RV can't make movies",
            message=problem + "\n\nPlayblast anyway? You'd get JPEG frames only, and "
                              "ShotGrid would get no review movie.",
            button=["Cancel", "Playblast Anyway"], defaultButton="Cancel",
            cancelButton="Cancel", dismissString="Cancel")
        return answer == "Playblast Anyway"

    def create_playblast(self):
        try:
            self.ensure_scene_saved()
            if not self.rv_ready_or_ask():
                return

            version_folder = self.get_next_version_folder(create=True)
            prefix = self.get_playblast_prefix(version_folder)
            start_frame, end_frame = self.get_frame_range()

            panel = self.get_active_model_panel()
            render_width, render_height = self.get_render_resolution()

            cmds.playblast(
                format="image",
                filename=prefix,
                sequenceTime=False,
                clearCache=True,
                viewer=False,
                showOrnaments=False,
                offScreen=True,
                percent=100,
                compression="jpg",
                quality=90,
                framePadding=4,
                startTime=start_frame,
                endTime=end_frame,
                forceOverwrite=True,
                widthHeight=[render_width, render_height]
            )

            self.last_created_version_folder = version_folder
            frame_files = self.get_frame_files(version_folder)
            media = None

            if frame_files:
                self.apply_burnins_to_sequence(frame_files)
                audio_path, audio_offset_seconds = self.get_scene_audio_for_encode(start_frame)
                media = self.finalize_playblast_frames(
                    prefix, frame_files, audio_path, audio_offset_seconds)

                open_in_rv = cmds.checkBox(self.widgets["open_in_rv"], q=True, value=True)
                if open_in_rv:
                    # An encoded mp4 already carries the audio -- only the
                    # rvio-less frame fallback needs it grouped in RV-side.
                    if audio_path and not media.lower().endswith(".mp4"):
                        audio_offset = self.get_scene_audio_info()[1]
                        self.open_in_rv_with_audio(media, audio_path, audio_offset, start_frame)
                    else:
                        self.open_in_rv(media)

            self.last_created_files = sorted(glob.glob(os.path.join(version_folder, "*")))

            if self.get_auto_prune_enabled():
                self.prune_old_versions(os.path.dirname(version_folder), self.get_max_versions_to_keep())

            self.refresh_ui_state()

            keep_files = cmds.checkBox(self.widgets["keep_files"], q=True, value=True)
            if not keep_files:
                cmds.inViewMessage(
                    amg='Playblast created. Use <hl>Delete Last Playblast</hl> when done reviewing.',
                    pos='midCenter',
                    fade=True
                )

            print("Playblast created:")
            print("  Scene: {0}".format(self.get_scene_name()))
            print("  Output: {0}".format(version_folder))
            print("  Resolution: {0} x {1}".format(render_width, render_height))
            print("  Media: {0}".format(media or "<no frames rendered>"))

        except Exception as exc:
            cmds.warning("Playblast failed: {0}".format(exc))
            raise

    def delete_last_playblast(self):
        if not self.last_created_version_folder:
            cmds.warning("No playblast has been created yet in this session.")
            return

        if not os.path.isdir(self.last_created_version_folder):
            cmds.warning("Last playblast folder no longer exists.")
            return

        try:
            shutil.rmtree(self.last_created_version_folder)

            shot_root = os.path.dirname(self.last_created_version_folder)
            if os.path.isdir(shot_root) and not os.listdir(shot_root):
                os.rmdir(shot_root)

            self.last_created_version_folder = ""
            self.last_created_files = []
            self.refresh_ui_state()

            cmds.inViewMessage(
                amg='Deleted last playblast.',
                pos='midCenter',
                fade=True
            )

        except Exception as exc:
            cmds.warning("Failed to delete last playblast: {0}".format(exc))

    def open_output_folder(self):
        try:
            next_version_folder = self.get_next_version_folder(create=False)
            parent_folder = os.path.dirname(next_version_folder)

            if not os.path.isdir(parent_folder):
                os.makedirs(parent_folder)

            if cmds.about(nt=True):
                os.startfile(parent_folder)
            elif cmds.about(mac=True):
                os.system('open "{0}"'.format(parent_folder.replace('"', '\\"')))
            else:
                os.system('xdg-open "{0}"'.format(parent_folder.replace('"', '\\"')))

        except Exception as exc:
            cmds.warning("Failed to open output folder: {0}".format(exc))

    def _import_shotgridConnect(self):
        try:
            import shotgridConnect
            return shotgridConnect
        except ImportError:
            cmds.warning(
                "shotSub: shotgridConnect.py (and its bundled shotgun_api3) "
                "must sit alongside shotSub.py — check pipeDev/shotSubDev."
            )
            return None

    def _get_machine_diagnostic_summary(self):
        """Short "which machine/who" identity string, used only to help
        diagnose a missing-review-movie publish (see publish_version()) --
        e.g. distinguishing a lab machine with a nonstandard RV install
        from a personal machine that never had RV installed at all."""
        student = self.get_artist_label() or "<unknown>"
        return (
            "Computer: {0}\n"
            "Windows user: {1}\n"
            "Artist: {2}\n"
            "Maya: {3}\n"
            "Time: {4}"
        ).format(
            os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME") or "<unknown>",
            os.environ.get("USERNAME") or os.environ.get("USER") or "<unknown>",
            student,
            cmds.about(version=True),
            datetime.now().isoformat(timespec="seconds"),
        )

    def publish_version(self, version_folder):
        """
        Hand-off to shotgridConnect.upload_playblast() for an explicit
        local version (picked from the Local Versions list, not
        necessarily this session's last playblast -- publishing is
        deliberately decoupled from playblast creation). The ShotGrid Shot
        or Asset comes from the pipe (get_shotgrid_entity), the Task from
        the department picked (publishTool_api.department_task).

        Normally sends the version's already-encoded mp4 + thumbnail (see
        finalize_playblast_frames()) -- no re-encode at publish time. Only a
        version that still holds JPEG frames (rvio-less fallback, or made
        before shotSub stopped keeping frames) is handed over as frames +
        rvio_path for upload_playblast() to encode. If there's no movie and
        rvio can't be found at all, machine_diagnostic is passed through so
        upload_playblast() can attach it to an automatic ShotGrid Note --
        see that function's docstring -- instead of the publish silently
        going out thumbnail-only with no record of why.
        """
        if not version_folder or not os.path.isdir(version_folder):
            cmds.warning("Selected version folder no longer exists.")
            return

        try:
            entity = self.get_shotgrid_entity()
        except Exception as exc:
            cmds.warning("shotSub: {0}".format(exc))
            return
        task_name = self.get_task_name()
        try:
            task = self._api().task_on(entity, task_name) if task_name else None
        except Exception as exc:
            cmds.warning("shotSub: couldn't find the {0} task: {1}".format(task_name, exc))
            task = None

        shotgridConnect = self._import_shotgridConnect()
        if not shotgridConnect:
            return

        files = self.get_frame_files(version_folder)
        # A folder that still has frames goes through upload_playblast()'s
        # own encode path, exactly as before -- any mp4 already beside them
        # came from an older publish-time encode and may predate the H.264 fix.
        movie_path = None if files else self.get_version_movie(version_folder)
        thumbnail_path = self.get_version_thumbnail(version_folder)
        notes = cmds.scrollField(self.widgets["publish_notes"], q=True, text=True).strip()
        rvio_path = None if movie_path else self.find_rv_executable("rvio")
        # Only used if upload_playblast() has to encode frames itself.
        audio_path, audio_offset_seconds = self.get_scene_audio_for_encode(self.get_frame_range()[0])

        machine_diagnostic = None
        if not movie_path and not rvio_path:
            machine_diagnostic = self._get_machine_diagnostic_summary()
            cmds.warning(
                "shotSub: RV's rvio tool was not found on this machine — this publish "
                "will go to ShotGrid with a thumbnail only, no review movie. A note "
                "with this machine's details has been attached to the Shot in ShotGrid."
            )

        version_name = os.path.basename(version_folder)
        if version_name in _JOBS.values():
            cmds.warning("shotSub: {0} is already on its way to ShotGrid.".format(version_name))
            return
        job = dict(
            log_path=self.get_publish_log_path(),
            version_name=version_name,
            task_label=task["content"] if task else "",
            upload=dict(
                entity_type=entity["type"],
                entity_id=entity["id"],
                version_folder=version_folder,
                files=files,
                movie_path=movie_path,
                thumbnail_path=thumbnail_path,
                notes=notes or None,
                fps=self.get_fps_value(),
                rvio_path=rvio_path,
                machine_diagnostic=machine_diagnostic,
                audio_path=audio_path,
                audio_offset_seconds=audio_offset_seconds,
                task_id=task["id"] if task else None,
                code=self.version_code(entity, version_folder),
            ),
        )
        # The upload runs in the background so Maya stays free (user,
        # 2026-12-13: "any publish process that can be better handled by a
        # background process ... will be worth fixing, in shotsub"). It
        # records the version as published itself, so Local Versions is
        # right even if Maya closes first.
        try:
            import publishTool_handoff as handoff
            job_id = handoff.queue_call("shotSub " + version_name, "shotSub.upload_version",
                                        job, kind=JOB_KIND)
        except Exception as exc:
            cmds.warning("shotSub: couldn't upload in the background ({0}), so Maya waits "
                         "for it.".format(exc))
            _report(upload_version(**job))
            return
        _watch(job_id, version_name)
        cmds.scrollField(self.widgets["publish_notes"], e=True, text="")
        self.refresh_ui_state()
        cmds.inViewMessage(
            amg="<hl>{0}</hl> is on its way to ShotGrid in the background: keep working.".format(
                version_name),
            pos="midCenter", fade=True)

    def publish_selected_version(self):
        version_folder = self.get_selected_version_folder()
        if not version_folder:
            cmds.warning("Select a local version to publish first.")
            return
        self.publish_version(version_folder)

    def play_selected_version_in_rv(self):
        version_folder = self.get_selected_version_folder()
        if not version_folder:
            cmds.warning("Select a local version to play first.")
            return
        media = self.get_version_media(version_folder)
        if not media:
            cmds.warning("No movie or frames found in {0} to play.".format(version_folder))
            return
        self.open_in_rv(media)


def _rvio_source_args(sequence, audio_path=None, audio_offset_seconds=0.0):
    """rvio input args: the bare sequence, or an RV source group
    `[ seq.#.jpg audio.wav -ao <secs> ]` pairing it with its audio."""
    if not audio_path:
        return [sequence]
    args = ["[", sequence, audio_path]
    if audio_offset_seconds:
        args += ["-ao", str(audio_offset_seconds)]
    return args + ["]"]


# ---------------------------------------------------------------------------
# Background uploads (publishTool_handoff.queue_call runs upload_version in
# its own mayapy; Maya watches for the result)
# ---------------------------------------------------------------------------

JOB_KIND = "shotSub"
_TOOL = globals().get("_TOOL")
_JOBS = globals().get("_JOBS") or {}         # job id -> version name
_TIMER = globals().get("_TIMER")


def record_published(log_path, version_name, sg_version_id=None):
    """Mark the version published in the shot's publish log."""
    linked_by = ""
    try:
        import shotgridConnect
        linked_by = shotgridConnect.current_login()
    except Exception:
        pass
    log = {}
    if os.path.isfile(log_path):
        try:
            with open(log_path, "r") as f:
                log = json.load(f)
        except (ValueError, OSError):
            log = {}
    log[version_name] = {
        "published_at": datetime.now().isoformat(timespec="seconds"),
        "published_by": linked_by,
        "sg_version_id": sg_version_id,
    }
    with open(log_path, "w") as f:
        json.dump(log, f, indent=2)


def upload_version(log_path, version_name, upload, task_label=""):
    """The ShotGrid upload (shotgridConnect.upload_playblast(**upload)),
    then the publish log. Runs in the background; returns the result dict
    Maya shows."""
    try:
        import shotgridConnect
        result = shotgridConnect.upload_playblast(**upload)
    except NotImplementedError as exc:
        text = "ShotGrid publish isn't built yet: {0}".format(exc)
        return {"ok": False, "version_name": version_name, "lines": [text], "failures": [text]}
    except Exception as exc:
        text = "{0}: failed to send it to ShotGrid: {1}".format(version_name, exc)
        return {"ok": False, "version_name": version_name, "lines": [text], "failures": [text]}
    sg_version_id = result.get("id") if isinstance(result, dict) else None
    warnings = []
    movie_problem = result.get("movie_problem") if isinstance(result, dict) else None
    if movie_problem:
        warnings.append("{0} went to ShotGrid with a thumbnail only.\n\n{1}".format(
            version_name, movie_problem))
    record_published(log_path, version_name, sg_version_id)
    return {"ok": True, "version_name": version_name, "sg_version_id": sg_version_id,
            "warnings": warnings, "failures": [],
            "lines": ["{0} published to ShotGrid{1}.".format(
                version_name, " for {0}".format(task_label) if task_label else "")]}


def _watch(job_id, version_name):
    global _TIMER
    _JOBS[job_id] = version_name
    if _TIMER is None:
        _TIMER = QtCore.QTimer()
        _TIMER.timeout.connect(_tick)
    if not _TIMER.isActive():
        _TIMER.start(3000)


def _tick():
    """The timer's slot: looks _check_jobs up each time (a reload's code)."""
    _check_jobs()


def _check_jobs():
    import publishTool_handoff as handoff
    for job_id in list(_JOBS):
        try:
            done = handoff.result(job_id)
        except Exception as exc:
            print("shotSub: couldn't read an upload's result: {0}".format(exc))
            continue
        if done is None:
            continue
        del _JOBS[job_id]
        if not done.get("gone"):
            _report(done)
        handoff.forget(job_id)
    if not _JOBS and _TIMER is not None:
        _TIMER.stop()


def _report(done):
    """Say how an upload went: a message when it's clean, a dialog if not."""
    lines = (done.get("lines") or []) + (done.get("warnings") or [])
    print("shotSub: " + "\n".join(lines))
    if done.get("ok") and not done.get("warnings"):
        cmds.inViewMessage(amg="shotSub: " + "<br>".join(done.get("lines") or []),
                           pos="topCenter", fade=True)
    else:
        cmds.confirmDialog(title="shotSub", button=["OK"],
                           message="\n\n".join(lines) or "The upload stopped without saying why.")
    if _TOOL is not None and cmds.window(ShotSub.WINDOW_NAME, exists=True):
        try:
            _TOOL.refresh_ui_state()
        except Exception:
            pass


def show_shotSub():
    tool = ShotSub()
    tool.show()
    return tool
