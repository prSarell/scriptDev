r"""
publishTool_lighting.py: the Lighting publish (user, 2026-12-09). A shot's
render settings, AOVs and lights go to the H drive so anyone can build
them into any shot.

The user's design, 2026-12-09:
  - "it requires a lighting publish for the preset to be available for
    everyone. We can just use the build tool to add it to the shot. the
    shelf tool can remain for the use of the individual artists"
  - "lighting can be shared from any shot to any shot"
  - "anyone can publish lights but only if they have their department set
    as lighting"
  - "Building the published lights with the build tool should give the
    same result as using the lighting presets tool locally."

So a Lighting publish is the Render Presets tool's preset (renderPresets_api:
the same capture, the same format), published like any shot publish:

    <shot>\scenes\lighting\<login>\<shot>_<login>_lighting_v###.json

a new numbered file every time, made on scratch and then sent to H, with a
ShotGrid Version (movie) on the shot's Lighting task. The textures the
lights use (an HDRI on a skydome, a gobo) travel with it, into the
version's sourceimages folder, and the published preset points at them
through $PIPE_SCRATCH, as a rig's textures do (publishTool_textures). Build
applies it with renderPresets_api.apply (buildTool_api.build_lights).
"""

import os
import json
from datetime import datetime

import maya.cmds as cmds

import publishTool_api as api
import publishTool_camera as cam
import publishTool_textures as textures
from publishTool_api import PublishError

LIGHT_CODE = "lighting"
LIGHT_LABEL = "Lighting"
TYPE_LABEL = "lights"
EXT = ".json"
TASK = api.SHOT_TASKS[LIGHT_CODE]       # the shot's Lighting task


def _presets():
    """renderPresets_api, the Render Presets tool's code (lightingDev)."""
    try:
        import renderPresets_api
    except ImportError:
        raise PublishError("The Render Presets tool (renderPresets_api) isn't installed: "
                           "reinstall the pipe.")
    return renderPresets_api


# ---------------------------------------------------------------------------
# Where it goes
# ---------------------------------------------------------------------------

def published_versions(h_root, rel_project, shot, login):
    """Version numbers this person has used for the shot's lighting."""
    return api.person_versions(h_root, rel_project, shot, login, LIGHT_CODE, ("json",))


def plan_lighting(scene_path, h_root, scratch_root):
    """Work out where a Lighting publish would go, without touching
    anything: the shot's scenes\\lighting\\<login>\\ on H."""
    h_root, scratch_root = api.resolve_root(h_root), api.resolve_root(scratch_root)
    api.check_roots(h_root, scratch_root)
    ctx = cam.shot_context(scene_path)
    if not api._same_path(ctx["root"], scratch_root):
        where = "the H drive" if api._same_path(ctx["root"], h_root) else ctx["root"]
        raise PublishError(
            "This scene isn't on your scratch drive (%s), it's on %s.\n"
            "Work from scratch and publish from there." % (scratch_root, where))
    rel_project = ctx["rel_folder"][:5]
    h_shot = os.path.join(h_root, *rel_project)
    if not api.hfs.isdir(h_shot):
        raise PublishError("No folder for shot %s on the H drive:\n%s" % (ctx["shot"], h_shot))
    login = api.who()
    h_folder = api.personal_folder(h_root, rel_project, login, LIGHT_CODE)
    versions = published_versions(h_root, rel_project, ctx["shot"], login)
    version = (versions[-1] + 1) if versions else 1
    ctx.update({
        "login": login,
        "code": LIGHT_CODE,
        "asset": ctx["shot"],                # what playblast_frames names things by
        "asset_project": ctx["shot_project"],
        "department": LIGHT_CODE,
        "h_folder": h_folder,
        "version": version,
        "dest": os.path.join(h_folder, api.published_name(ctx["shot"], login, LIGHT_CODE,
                                                          version, EXT)),
    })
    return ctx


# ---------------------------------------------------------------------------
# What it carries
# ---------------------------------------------------------------------------

def light_texture_entries():
    """The texture nodes feeding the scene's lights (what the preset remakes
    with them: an HDRI on a skydome, a gobo), as publishTool_textures.collect
    gives them. Referenced ones don't count (their file publishes them).
    Raises PublishError listing any whose files are missing: a publish
    pointing at a missing HDRI would light every shot it's built into
    wrong."""
    rp = _presets()
    nodes = set()
    for shape in rp.light_shapes():
        for _, node, _ in rp._feeds(shape):
            if (cmds.nodeType(node) in textures.TEXTURE_NODES
                    and not cmds.referenceQuery(node, isNodeReferenced=True)):
                nodes.add(cmds.ls(node, long=True)[0])
    entries, missing = [], []
    for node in sorted(nodes):
        written, files = textures.node_files(node)
        if files is None:
            continue                    # no file set on it: nothing to carry
        if not files:
            missing.append("%s: %s" % (node.split("|")[-1], written))
            continue
        entries.append({"uuid": cmds.ls(node, uuid=True)[0], "node": node,
                        "attr": textures._attr(node), "written": written, "files": files})
    if missing:
        raise PublishError(
            "These light textures are missing, so the lighting would be wrong in every "
            "shot it's built into:\n  %s\n\nFind the files (File > File Path Editor "
            "helps), point the nodes at them, save, and publish again."
            % "\n  ".join(missing))
    return entries


def write_lighting(plan, scene_path):
    """Write the publish to plan['dest'] (inside api.Staged: on scratch):
    the light textures into the version's sourceimages folder, then the
    preset, captured while the texture nodes point at those copies. Locked,
    like every publish. Returns the preset."""
    rp = _presets()
    entries = light_texture_entries()
    folder = os.path.dirname(plan["dest"])
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with textures.PublishedTextures(entries, plan) as carried:
        preset = rp.capture(os.path.splitext(os.path.basename(plan["dest"]))[0])
        preset.update({
            "savedBy": plan["login"],           # the pipe's login, not Windows'
            "published": datetime.now().isoformat(timespec="seconds"),
            "shot": plan["shot"], "sequence": plan["seq"], "film": plan["film"],
            "department": LIGHT_CODE, "version": plan["version"],
            "sourceScene": os.path.normpath(scene_path),
            "textures": carried.stamp_textures,
        })
        tmp = plan["dest"] + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(preset, f, indent=2, sort_keys=True)
        os.replace(tmp, plan["dest"])
    api._lock(plan["dest"])
    plan["lights"] = len(preset.get("lights") or [])
    plan["warnings"] = []
    if preset.get("skippedLights"):
        plan["warnings"].append(
            "Not in the publish (a mesh light needs its mesh, so it can't be remade in "
            "another shot): %s" % ", ".join(preset["skippedLights"]))
    return preset


def shot_camera():
    """camera1 (Build's shot camera) to playblast through, or None."""
    for node in cmds.ls("camera1", long=True, type="transform") or []:
        if cmds.listRelatives(node, shapes=True, type="camera"):
            return node
    return None


# ---------------------------------------------------------------------------
# One-click Lighting publish
# ---------------------------------------------------------------------------

def publish_lighting(scene_path, h_root, scratch_root, notes="", review=None):
    """ShotGrid lookup -> playblast -> textures + preset made on scratch and
    sent to H -> ShotGrid Version on the shot's Lighting task."""
    h_root = api.resolve_root(h_root)
    api.check_script_nodes()
    plan = plan_lighting(scene_path, h_root, scratch_root)
    plan["objects"] = []
    light_texture_entries()         # a missing HDRI stops it before the playblast
    plan["sg_shot"] = cam.find_shotgrid_shot(plan, h_root)
    plan["sg_task"] = api.task_on(plan["sg_shot"], TASK)
    plan["final"] = api.newest_approved(plan["sg_shot"], plan["sg_task"])
    api.check_rv()
    start = int(cmds.playbackOptions(query=True, minTime=True))
    plan["frames_folder"], files = api.playblast_frames(plan, None, camera=shot_camera())
    plan["audio"], audio_offset = api.scene_audio(start)
    api.review_before_publish(plan, review, plan["shot_project"], plan["audio"], audio_offset)

    try:
        # Made on scratch, then sent to H (PIPE_RULES rule 14); the preset
        # last, so Build never sees one whose textures aren't there yet.
        with api.Staged(plan, h_root, scratch_root, last=[plan["dest"]]):
            write_lighting(plan, scene_path)
    except Exception:
        api.remove_frames(plan["frames_folder"], plan["shot_project"])
        raise

    note = ("Published lighting v%03d to the H drive:\n%s\n(from %s: %d light(s), render "
            "settings and AOVs)" % (plan["version"], plan["dest"],
                                    os.path.basename(scene_path), plan["lights"]))
    if notes.strip():
        note = notes.strip() + "\n\n---\n" + note
    plan["sg_version"] = plan["sg_error"] = None
    rvio = api.find_rvio()
    plan["movie_warning"] = None if rvio else (
        "RV's rvio wasn't found on this machine, so ShotGrid got a thumbnail "
        "but no playable movie.")
    try:
        plan["sg_version"] = api.upload_with_audio(
            api._shotgrid(), plan, plan["audio"], audio_offset,
            "Shot", plan["sg_shot"]["id"], plan["frames_folder"],
            files=files, notes=note, fps=api._scene_fps(), rvio_path=rvio,
            machine_diagnostic=plan["movie_warning"])
    except Exception as e:     # files already on the H drive; report, don't lose them
        plan["sg_error"] = str(e)
    else:
        api.link_version_to_task(plan, plan["sg_task"])
        if not api.note_no_movie(plan):
            api.remove_frames(plan["frames_folder"], plan["shot_project"])
    return plan
