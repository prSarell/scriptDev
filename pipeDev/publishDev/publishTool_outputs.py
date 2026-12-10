"""
Publish Tool — output files for other software (user, 2026-10-30)

A Modeling publish (any modelled asset, environments included) can also
write ABC, USD, FBX and OBJ, ticked per row in the publish list. They are
made from exactly what goes in the .ma (the clean copy in its pipe group,
no namespaces) and go in one folder beside it, so the folder can be handed
to another program (e.g. Unreal) on its own:

    <asset>\\scenes\\model\\<login>\\<published name>_exports\\   (spec §4g)
        <published name>.abc        geometry, one frame, world space, UVs
        <published name>.usd        USD with UsdPreviewSurface materials,
                                    textures in textures\\ beside it
                                    (relative paths); the top prim is the
                                    default prim, kind component, and
                                    geo|render / geo|proxy get their USD
                                    purpose when there is a proxy (user,
                                    2026-11-20 / 11-23; see modelTool_usd)
        <published name>.usdz       the same, textures packed inside
        <published name>.fbx        textures embedded
        <published name>.obj/.mtl   + textures\\ (copies, .mtl points there).
                                    OBJ only carries Maya's basic shaders
                                    (Lambert, Blinn, Phong).

The textures come from the version's published copies on the H drive. Each
asset remembers its ticks (user: "always remembers"), on the H drive in
<asset>\\data\\publish\\outputs.json. A failed export fails the publish.
No UI, so it can be tested under mayapy.
"""

import os
import posixpath
import re
import json
import shutil
import tempfile
from datetime import datetime

import maya.cmds as cmds
import maya.mel as mel

import publishTool_api as api
from publishTool_api import PublishError
import publishTool_textures as tex

# (label, key): the publish list's columns, in order.
FORMATS = [("ABC", "abc"), ("USD", "usd"), ("FBX", "fbx"), ("OBJ", "obj")]
FORMAT_KEYS = [key for _, key in FORMATS]
LABELS = dict((key, label) for label, key in FORMATS)
PLUGINS = {"abc": "AbcExport", "usd": "mayaUsdPlugin", "fbx": "fbxmaya", "obj": "objExport"}
EXTENSIONS = {"abc": ".abc", "usd": ".usd", "fbx": ".fbx", "obj": ".obj"}   # USD: + .usdz
FOLDER_SUFFIX = "_exports"
REMEMBER = ("data", "publish", "outputs.json")


# ---------------------------------------------------------------------------
# What each asset remembers
# ---------------------------------------------------------------------------

def remembered_path(h_root, film, asset_type, asset):
    return os.path.join(h_root, film, "maya", "assets", asset_type, asset, *REMEMBER)


def remembered(h_root, film, asset_type, asset):
    """The formats this asset was last published with ([] if none yet)."""
    try:
        data = api.hfs.read_json(remembered_path(h_root, film, asset_type, asset))
        return [k for k in data.get("formats", []) if k in FORMAT_KEYS]
    except (IOError, OSError, ValueError, AttributeError, api.hfs.HError):
        return []


def remember(h_root, film, asset_type, asset, formats):
    path = remembered_path(h_root, film, asset_type, asset)
    if api.hfs.is_cloud(path):
        return      # it overwrites a file on H: not on Google Drive (OPEN)
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    try:
        login = api.who()
    except PublishError:
        login = ""
    with open(path, "w") as f:
        json.dump({"formats": [k for k in FORMAT_KEYS if k in formats], "saved_by": login,
                   "saved": datetime.now().isoformat(timespec="seconds")}, f, indent=2)


# ---------------------------------------------------------------------------
# Writing them
# ---------------------------------------------------------------------------

def check(formats):
    """Load the exporters needed, before anything is published: one that
    won't load stops the publish here."""
    missing = []
    for key in formats:
        try:
            cmds.loadPlugin(PLUGINS[key], quiet=True)
        except RuntimeError:
            missing.append("%s (%s)" % (LABELS[key], PLUGINS[key]))
    if missing:
        raise PublishError("These exporters won't load in this Maya, so nothing was "
                           "published: %s\nUntick them, or ask your teacher." % ", ".join(missing))


def folder_of(dest):
    return os.path.splitext(dest)[0] + FOLDER_SUFFIX


class _RealTextures(object):
    """While inside, texture and image-plane nodes under roots point at the
    version's real texture copies on the H drive instead of their
    $PIPE_SCRATCH paths (which only resolve once Build has pulled them), so
    the exporters can embed and copy them."""

    def __init__(self, roots, h_root):
        self.roots, self.h_root, self.changed = roots, h_root, []
        self.temp = None        # Google Drive: textures fetched to read
        self.files = {}         # file name -> real path, of every texture used

    def __enter__(self):
        prefix = "$%s/" % tex.VAR
        attrs = dict(tex.TEXTURE_NODES, **tex.IMAGE_PLANES)
        # Everything under the roots (image planes are in the hierarchy),
        # and the whole shading network of every shading group they use.
        dag = cmds.ls(self.roots, long=True) or []
        dag += cmds.listRelatives(dag, allDescendents=True, fullPath=True) or []
        groups = set(cmds.listConnections(cmds.ls(dag, shapes=True) or [],
                                          type="shadingEngine") or [])
        network = dag + (cmds.listHistory(list(groups)) if groups else [])
        # By each node's type: ls(type=...) finds nothing at all if one of
        # the types isn't loaded (aiImage without Arnold).
        for node in set(n for n in network if cmds.objExists(n)
                        and cmds.nodeType(n) in attrs):
            attr = attrs[cmds.nodeType(node)]
            plug = "%s.%s" % (node, attr)
            path = cmds.getAttr(plug) or ""
            if not path.startswith(prefix):
                self.files.setdefault(os.path.basename(path), os.path.expandvars(path))
                continue
            parts = path[len(prefix):].split("/")
            # <film>/maya/publish/<below maya> -> <h_root>\<film>\maya\<below maya>
            if len(parts) < 4 or parts[1] != "maya" or parts[2] != "publish":
                continue
            real = os.path.join(self.h_root, parts[0], "maya", *parts[3:])
            if not tex.exists(real):
                # Published before this publish (another asset's textures):
                # on H, not in this publish's staging folder.
                real = self._readable(api.on_h(real), path)
            real = real.replace("\\", "/")
            locked = cmds.getAttr(plug, lock=True)
            if locked:
                cmds.setAttr(plug, lock=False)
            cmds.setAttr(plug, real, type="string")
            self.changed.append((plug, path, locked))
            self.files[os.path.basename(real)] = real
        return self

    def _readable(self, real, path):
        """A texture on H as a file Maya and USD can open. Google Drive
        (2026-12-03) isn't one: Build's scratch copy, else fetched to a temp
        folder for this publish."""
        if not api.hfs.is_cloud(real):
            return real
        local = os.path.normpath(os.path.expandvars(path))
        if tex.exists(local):
            return local
        tiles = tex.token_files(real)
        found = [real] if tiles is None and api.hfs.isfile(real) else tiles or []
        if not found:
            return local
        self.temp = self.temp or tempfile.mkdtemp(prefix="pipeTextures_")
        # By its folder on H, so two textures with one name stay apart.
        folder = os.path.join(self.temp, "%d" % len(os.listdir(self.temp)))
        for f in found:
            api.hfs.fetch(f, os.path.join(folder, os.path.basename(f)))
        return os.path.join(folder, os.path.basename(real))

    def __exit__(self, *exc):
        for plug, path, locked in reversed(self.changed):
            if cmds.objExists(plug.split(".")[0]):
                cmds.setAttr(plug, path, type="string")
                if locked:
                    cmds.setAttr(plug, lock=True)
        if self.temp:
            shutil.rmtree(self.temp, ignore_errors=True)
        return False


def _abc(roots, path, textures):
    frame = int(cmds.currentTime(query=True))
    cmds.AbcExport(j="-frameRange %d %d -uvWrite -worldSpace -writeVisibility "
                     "-dataFormat ogawa %s -file %s" % (
                         frame, frame, " ".join("-root %s" % r for r in roots),
                         path.replace("\\", "/")))


def _usd(roots, path, textures):
    """A plain .usd with its textures copied to textures\\ beside it, and
    the same packed as one .usdz (user, 2026-11-20: ".usd + .usdz")."""
    cmds.select(roots, replace=True)
    cmds.mayaUSDExport(file=path.replace("\\", "/"), selection=True,
                       shadingMode="useRegistry", convertMaterialsTo=["UsdPreviewSurface"])
    finish_usd(path, textures)
    from pxr import Sdf, UsdUtils
    usdz = os.path.splitext(path)[0] + ".usdz"
    if not UsdUtils.CreateNewUsdzPackage(Sdf.AssetPath(path.replace("\\", "/")),
                                         usdz.replace("\\", "/")) or not os.path.isfile(usdz):
        raise PublishError("the .usdz package wasn't made")
    return [usdz]


# The model's USD layout (user, 2026-11-20; modelTool_usd builds it):
#   <asset>_model_GRP   default prim, kind component
#     geo
#       render          purpose render: the meshes that render
#       proxy           purpose proxy: an optional light stand-in
#   Purposes are set only when proxy has geometry (render's proxyPrim
#   points at it); with no proxy, render is left untagged so it shows
#   everywhere, Maya's USD stage included (user 2026-11-23).
#     mtl               materials (the exporter writes them)
USD_PURPOSES = (("geo", "render", "render"), ("geo", "proxy", "proxy"))


def finish_usd(path, textures):
    """What mayaUSDExport leaves out: the top prim as the default prim and a
    component (what USD tools expect of an asset), render/proxy purposes
    (only when proxy has geometry),
    and texture paths relative to the file (textures\\<name>, copied from
    textures, file name -> real path) so the folder works anywhere."""
    from pxr import Usd, UsdGeom, Kind, Sdf
    stage = Usd.Stage.Open(path.replace("\\", "/"))
    tops = list(stage.GetPseudoRoot().GetChildren())
    if tops:
        stage.SetDefaultPrim(tops[0])
        if len(tops) == 1:
            Usd.ModelAPI(tops[0]).SetKind(Kind.Tokens.component)
    for top in tops:
        geo = top.GetChild("geo")
        parts = dict((child, geo.GetChild(child) if geo else None)
                     for _, child, _ in USD_PURPOSES)
        # Purposes only when there's a proxy to stand in (user 2026-11-23):
        # Maya's USD stage draws proxy, not render, by default, so a model
        # with render tagged and no proxy would show nothing there.
        proxy = parts["proxy"]
        if not (proxy and any(p.IsA(UsdGeom.Gprim) for p in Usd.PrimRange(proxy))):
            continue
        for group, child, purpose in USD_PURPOSES:
            prim = parts[child]
            if prim and prim.IsA(UsdGeom.Imageable):
                UsdGeom.Imageable(prim).CreatePurposeAttr().Set(purpose)
        if parts["render"]:
            UsdGeom.Imageable(parts["render"]).SetProxyPrim(proxy)
    folder = os.path.join(os.path.dirname(path), "textures")
    for prim in stage.Traverse():
        for attr in prim.GetAttributes():
            if attr.GetTypeName() != Sdf.ValueTypeNames.Asset:
                continue
            value = attr.Get()
            if not value or not value.path:
                continue
            name = os.path.basename(value.path.replace("\\", "/"))
            if textures.get(name) and os.path.isfile(textures[name]):
                files = [textures[name]]
            else:
                src, files = texture_files(value, path)
                name = os.path.basename(src)
            if not files:
                continue
            if not os.path.isdir(folder):
                os.makedirs(folder)
            for f in files:             # every UDIM tile of a pattern
                target = os.path.join(folder, os.path.basename(f))
                if not os.path.isfile(target):
                    shutil.copy2(f, target)
            attr.Set(Sdf.AssetPath("./textures/" + name))
    unlit_materials(stage)
    stage.GetRootLayer().Save()


CACHE_TEXTURES = "_textures"        # <cache stem>_textures\ beside a USD cache


def texture_files(value, layer_path):
    """(path, [files on disk]) for one of a USD layer's asset paths. A
    UDIM pattern (<UDIM>, user 2026-12-01: "account for UDIM workflows")
    gives every tile; [] = nothing on disk."""
    raw = os.path.expandvars(value.path)
    if not os.path.isabs(raw):
        raw = os.path.join(os.path.dirname(layer_path), raw)
    raw = os.path.normpath(raw)
    tiles = tex.token_files(raw)
    if tiles is not None:
        return raw, tiles
    src = value.resolvedPath or raw
    return src, ([src] if os.path.isfile(src) else [])


def published_texture(src, cache_path):
    """The path a cache at cache_path (H drive, or this publish's staging
    copy of it) uses for a texture that's already on pipe, or None. On pipe
    (project lead, 2026-12-01: Publish brings off-pipe textures on pipe,
    once): Build's scratch copy of a published file,
    <scratch>\\<film>\\maya\\publish\\<x>, or the file on H itself, when
    <H>\\<film>\\maya\\<x> is on H. The answer is relative to the cache, so
    it reads the same on H and in anyone's scratch publish folder."""
    try:
        _, rel = api.find_film_folder(src)
        h_root, cache_rel = api.find_film_folder(api.on_h(cache_path))
    except api.PublishError:
        return None
    if len(rel) < 3 or rel[0].lower() != cache_rel[0].lower() or rel[1].lower() != "maya":
        return None
    inside = rel[3:] if rel[2].lower() == "publish" else rel[2:]
    if not inside or not api.hfs.isfile(os.path.join(h_root, cache_rel[0], "maya", *inside)):
        return None
    return posixpath.relpath("/".join(inside), "/".join(cache_rel[2:-1]))


def finish_cache_usd(path):
    """A USD cache's textures (2026-11-30: "no textures on any usd
    caches"): mayaUSDExport writes each texture as the absolute path it had
    in the animator's scene, which no other machine has. A texture already
    on pipe (a published asset's, through Build's scratch copy) is pointed
    at where it's published, relatively; Build pulls it with the cache. An
    off-pipe one is brought on pipe: copied into <cache stem>_textures\\
    beside the cache and pointed at there. Two different files with the
    same name get numbered. Then the unlit fix (unlit_materials). Returns
    the texture files copied. A UDIM pattern travels whole: every tile."""
    from pxr import Usd, Sdf
    stage = Usd.Stage.Open(path.replace("\\", "/"))
    stem = os.path.splitext(os.path.basename(path))[0]
    folder = os.path.join(os.path.dirname(path), stem + CACHE_TEXTURES)
    copied = {}                 # source (normalised) -> name in the folder
    written = []
    for prim in stage.Traverse():
        for attr in prim.GetAttributes():
            if attr.GetTypeName() != Sdf.ValueTypeNames.Asset:
                continue
            value = attr.Get()
            if not value or not value.path:
                continue
            src, files = texture_files(value, path)
            if not files:
                continue
            published = published_texture(files[0], path)
            if published:
                # A pattern: the tile's folder, the pattern's name.
                attr.Set(Sdf.AssetPath(posixpath.join(posixpath.dirname(published),
                                                      os.path.basename(src))))
                continue
            key = os.path.normcase(os.path.normpath(src))
            if key not in copied:
                # Two different textures with the same name: the second in
                # its own numbered subfolder (tiles stay together).
                name, n = os.path.basename(src), 0
                while name.lower() in (v.lower() for v in copied.values()):
                    n += 1
                    name = "%d/%s" % (n, os.path.basename(src))
                sub = os.path.join(folder, *name.split("/")[:-1])
                if not os.path.isdir(sub):
                    os.makedirs(sub)
                for f in files:
                    target = os.path.join(sub, os.path.basename(f))
                    shutil.copy2(f, target)
                    api._lock(target)
                    written.append(target)
                copied[key] = name
            attr.Set(Sdf.AssetPath("./%s%s/%s" % (stem, CACHE_TEXTURES, copied[key])))
    unlit_materials(stage)
    stage.GetRootLayer().Save()
    return written


PREVIEW_SCOPE = "preview"


def add_preview_materials(path, preview_path):
    """Give each material in the cache at path its own UsdPreviewSurface
    network, taken from preview_path (the same items exported with
    UsdPreviewSurface only). With Arnold's export (jobContext Arnold) in
    the same pass, mayaUSDExport writes both onto the same shader prims and
    Arnold's wins, so the material's surface (what Maya's viewport and USD
    tools draw) pointed at an Arnold lambert: no textures on screen
    (2026-12-01). The preview network goes into <material>/preview/,
    outputs:surface points at it; Arnold's outputs are untouched. The
    preview material is found at the same path, or (the two exports can
    name a material differently: Scout's lambert3SG2 vs lambert3SG1) as
    the one the same mesh is bound to in the preview export. Returns the
    materials fixed."""
    from pxr import Usd, Sdf, UsdShade
    stage = Usd.Stage.Open(path.replace("\\", "/"))
    preview_stage = Usd.Stage.Open(preview_path.replace("\\", "/"))
    # An unlit sky (surfaceShader) comes out of the preview pass wired
    # straight to its texture, not a surface, and Arnold's pass overwrote
    # the cache's copy, so neither fix took it (fieldB's sky grey in
    # SEQ010_010 anim v004, 2026-12-10): the unlit surface goes in on the
    # preview side first (in memory), then it's merged like any other.
    unlit_materials(preview_stage)
    preview = preview_stage.GetRootLayer()
    layer = stage.GetRootLayer()

    def preview_surface(material):
        sources = material.GetSurfaceOutput().GetConnectedSources()[0]
        return sources and UsdShade.Shader(sources[0].source.GetPrim()).GetIdAttr().Get() \
            == "UsdPreviewSurface"

    bound = {}          # material path -> prims bound to it
    for prim in stage.Traverse():
        target = UsdShade.MaterialBindingAPI(prim).GetDirectBinding().GetMaterialPath()
        if target:
            bound.setdefault(target, []).append(prim.GetPath())
    fixed = []
    for prim in stage.Traverse():
        if not prim.IsA(UsdShade.Material) or preview_surface(UsdShade.Material(prim)):
            continue        # already right (no collision)
        # Arnold's pass can bind a face set (GeomSubset "subset") under the
        # mesh, which the preview pass doesn't have (Scout's boots, hair,
        # dress, 2026-12-01): its mesh's binding there.
        in_preview = [preview_stage.GetPrimAtPath(p) or preview_stage.GetPrimAtPath(p.GetParentPath())
                      for p in bound.get(prim.GetPath(), [])]
        candidates = [prim.GetPath()] + [
            UsdShade.MaterialBindingAPI(q).GetDirectBinding().GetMaterialPath()
            for q in in_preview if q]
        found = next((c for c in candidates if c and preview_stage.GetPrimAtPath(c)
                      and preview_stage.GetPrimAtPath(c).IsA(UsdShade.Material)
                      and preview_surface(UsdShade.Material(preview_stage.GetPrimAtPath(c)))),
                     None)
        if not found:
            continue
        out = preview.GetPrimAtPath(found).attributes.get("outputs:surface")
        targets = out.connectionPathList.GetAddedOrExplicitItems() if out else []
        if not targets:
            continue
        scope = prim.GetPath().AppendChild(PREVIEW_SCOPE)
        # Only the shaders: CopySpec moves connections inside the copied
        # prim along with it.
        Sdf.CopySpec(preview, found, layer, scope)
        spec = layer.GetPrimAtPath(scope)
        spec.typeName = "NodeGraph"
        for prop in [p for p in spec.properties if p.name.startswith("outputs:")
                     or isinstance(p, Sdf.RelationshipSpec)]:
            spec.RemoveProperty(prop)
        target = scope.AppendPath(targets[0].MakeRelativePath(found))
        surface = UsdShade.Material(prim).CreateSurfaceOutput()
        surface.GetAttr().SetConnections([target])
        fixed.append(prim.GetName())
    layer.Save()
    return fixed


def unlit_materials(stage):
    """Maya's surfaceShader (flat, unlit: the environment's sky, backdrops)
    has no USD translation: mayaUSDExport wires the material's surface
    straight to the texture behind it, which no renderer can draw, so the
    sky came into shots grey (2026-11-30). Put a UsdPreviewSurface in
    between that shows the texture unlit: black, no reflection, the texture
    as its emission. Returns the materials fixed."""
    from pxr import UsdShade, Sdf
    fixed = []
    for prim in stage.Traverse():
        if not prim.IsA(UsdShade.Material):
            continue
        material = UsdShade.Material(prim)
        surface = material.GetSurfaceOutput()
        sources = surface.GetConnectedSources()[0] if surface else []
        if not sources:
            continue
        source = UsdShade.Shader(sources[0].source.GetPrim())
        if source.GetIdAttr().Get() != "UsdUVTexture":
            continue
        unlit = UsdShade.Shader.Define(stage, prim.GetPath().AppendChild("unlit"))
        unlit.CreateIdAttr("UsdPreviewSurface")
        unlit.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set((0.0, 0.0, 0.0))
        unlit.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(1.0)
        unlit.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(0.0)
        unlit.CreateInput("specularColor", Sdf.ValueTypeNames.Color3f).Set((0.0, 0.0, 0.0))
        unlit.CreateInput("useSpecularWorkflow", Sdf.ValueTypeNames.Int).Set(1)
        rgb = source.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
        unlit.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(rgb)
        surface.ClearSources()
        surface.ConnectToSource(unlit.CreateOutput("surface", Sdf.ValueTypeNames.Token))
        stale = source.GetOutput("surface")
        if stale:
            source.GetPrim().RemoveProperty(stale.GetAttr().GetName())
        fixed.append(prim.GetPath().pathString)
    return fixed


def _fbx(roots, path, textures):
    cmds.select(roots, replace=True)
    mel.eval("FBXResetExport")
    mel.eval("FBXExportEmbeddedTextures -v true")
    mel.eval("FBXExportAnimationOnly -v false")
    mel.eval('FBXExport -f "%s" -s' % path.replace("\\", "/"))


MAP_RE = re.compile(r"^(\s*(?:map_\w+|bump|disp|decal|refl)\b.*?\s)(\S+)\s*$")


def _obj(roots, path, textures):
    cmds.select(roots, replace=True)
    cmds.file(path, exportSelected=True, type="OBJexport", force=True,
              options="groups=1;ptgroups=1;materials=1;smoothing=1;normals=1")
    # The .mtl names each texture by file name only: copy them beside it
    # (from textures, file name -> real path) and point there, so the
    # folder works on its own.
    mtl = os.path.splitext(path)[0] + ".mtl"
    if not os.path.isfile(mtl):
        return
    folder = os.path.join(os.path.dirname(path), "textures")
    lines = []
    with open(mtl, "r") as f:
        for line in f:
            match = MAP_RE.match(line.rstrip("\n"))
            name = match and os.path.basename(match.group(2).replace("\\", "/"))
            src = textures.get(name) if name else None
            if src and os.path.isfile(src):
                if not os.path.isdir(folder):
                    os.makedirs(folder)
                target = os.path.join(folder, os.path.basename(src))
                if not os.path.isfile(target):      # the USD may have copied it (read-only)
                    shutil.copy2(src, target)
                line = "%stextures/%s\n" % (match.group(1), os.path.basename(src))
            lines.append(line)
    with open(mtl, "w") as f:
        f.writelines(lines)


WRITERS = {"abc": _abc, "usd": _usd, "fbx": _fbx, "obj": _obj}


def write(plan, roots):
    """Write the ticked formats (plan['outputs']) for roots, the published
    copy's top nodes, while they're in the scene. Records what was written
    in plan['outputs_written']. Any failure removes the folder and raises."""
    formats = [k for k in FORMAT_KEYS if k in (plan.get("outputs") or [])]
    plan["outputs_written"] = []
    if not formats:
        return []
    check(formats)
    folder = folder_of(plan["dest"])
    if os.path.exists(folder):
        raise PublishError("%s already exists — try again." % folder)
    os.makedirs(folder)
    stem = os.path.splitext(os.path.basename(plan["dest"]))[0]
    h_root = api.find_film_folder(plan["dest"])[0]
    selection = cmds.ls(selection=True)
    try:
        with _RealTextures(roots, h_root) as real:
            for key in formats:
                path = os.path.join(folder, stem + EXTENSIONS[key])
                try:
                    extra = WRITERS[key](roots, path, real.files) or []
                except Exception as e:
                    raise PublishError("The %s export failed, so nothing was published: %s"
                                       % (LABELS[key], e))
                if not os.path.isfile(path):
                    raise PublishError("The %s export wrote nothing, so nothing was "
                                       "published." % LABELS[key])
                plan["outputs_written"] += [path] + list(extra)
        for dirpath, _, names in os.walk(folder):
            for name in names:
                api._lock(os.path.join(dirpath, name))
    except Exception:
        remove(folder)
        plan["outputs_written"] = []
        raise
    finally:
        cmds.select(selection, replace=True) if selection else cmds.select(clear=True)
    return plan["outputs_written"]


def remove(folder):
    """Remove an outputs folder (its files are read-only)."""
    if not os.path.isdir(folder):
        return
    for dirpath, _, names in os.walk(folder):
        for name in names:
            os.chmod(os.path.join(dirpath, name), 0o666)
    shutil.rmtree(folder, ignore_errors=True)
