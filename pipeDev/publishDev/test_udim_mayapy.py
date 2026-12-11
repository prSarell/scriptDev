# UDIM textures through the pipe (user, 2026-12-01: "account for UDIM
# workflows in our model publishing and generally in the pipe"): every tile
# travels with the .ma publish (Maya file node, Arnold aiImage <udim>), the
# model's .usd / .usdz, and USD caches (off pipe: copied; already published:
# pointed at), and Build finds every tile a USD needs.
# Run: mayapy test_udim_mayapy.py
import os, sys, stat, shutil, tempfile, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "buildDev"))
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
cmds.loadPlugin("mayaUsdPlugin", quiet=True)
try:
    cmds.loadPlugin("mtoa", quiet=True)
except RuntimeError:
    pass
import publishTool_api as api
import publishTool_textures as tex
import publishTool_outputs as out
import buildTool_api as build
from pxr import Usd, Sdf

ok = []
def check(label, cond):
    ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

base = tempfile.mkdtemp(prefix="udim_")
H, SC = os.path.join(base, "H"), os.path.join(base, "scratch")
PNG = next(os.path.join(r, f) for r, _, fs in os.walk(os.path.join(os.environ.get(
    "MAYA_LOCATION", r"C:\Program Files\Autodesk\Maya2027"), "icons"))
    for f in fs if f.endswith(".png"))
painter = os.path.join(SC, "painter_export")
os.makedirs(painter)
for t in (1001, 1002):
    for map_ in ("BaseColor", "Rough"):
        shutil.copy(PNG, os.path.join(painter, "body_%s.%d.png" % (map_, t)))


def asset_paths(usd):
    stage = Usd.Stage.Open(usd.replace("\\", "/"))
    return sorted(a.Get().path for p in stage.Traverse() for a in p.GetAttributes()
                  if a.GetTypeName() == Sdf.ValueTypeNames.Asset and a.Get() and a.Get().path)


def listing(folder):
    return sorted(os.path.relpath(os.path.join(d, n), folder).replace("\\", "/")
                  for d, _, ns in os.walk(folder) for n in ns)


# A plane across tiles 1001 and 1002, a Maya file node on its tiles.
geo = cmds.polyPlane(name="body_geo", sx=2, sy=1)[0]
cmds.polyEditUV(geo + ".map[*]", scaleU=0.5, pivotU=0, pivotV=0)
cmds.polyEditUV(cmds.polyListComponentConversion(geo + ".f[1]", toUV=True), uValue=1.0)
mat = cmds.shadingNode("lambert", asShader=True, name="body_MTL")
sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="bodySG")
cmds.connectAttr(mat + ".outColor", sg + ".surfaceShader")
f = cmds.shadingNode("file", asTexture=True, name="body_file")
cmds.setAttr(f + ".fileTextureName", os.path.join(painter, "body_BaseColor.1001.png")
             .replace("\\", "/"), type="string")
cmds.setAttr(f + ".uvTilingMode", 3)
cmds.connectAttr(f + ".outColor", mat + ".color")
cmds.sets(geo, edit=True, forceElement=sg)

# --- tile tokens -----------------------------------------------------------
check("token_files: <udim> finds every tile, any case",
      [os.path.basename(p) for p in tex.token_files(os.path.join(painter, "body_Rough.<UDIM>.png"))]
      == ["body_Rough.1001.png", "body_Rough.1002.png"])
check("token_files: no token -> None; no tiles -> []",
      tex.token_files(os.path.join(painter, "body_Rough.1001.png")) is None
      and tex.token_files(os.path.join(painter, "nothing.<udim>.png")) == [])

# --- .ma publish: Arnold's aiImage <udim> ----------------------------------
if cmds.pluginInfo("mtoa", query=True, loaded=True):
    ai = cmds.shadingNode("aiImage", asTexture=True, name="rough_aiImage")
    cmds.setAttr(ai + ".filename", os.path.join(painter, "body_Rough.<udim>.png")
                 .replace("\\", "/"), type="string")
    cmds.connectAttr(ai + ".outColorR", mat + ".diffuse")
    by = dict((e["node"].split("|")[-1], e) for e in tex.collect([geo]))
    check("aiImage <udim>: collected with every tile, not refused as missing",
          sorted(os.path.basename(p) for p in by["rough_aiImage"]["files"])
          == ["body_Rough.1001.png", "body_Rough.1002.png"])
    check("file node UDIM: every tile",
          sorted(os.path.basename(p) for p in by["body_file"]["files"])
          == ["body_BaseColor.1001.png", "body_BaseColor.1002.png"])
    asset = os.path.join(H, "NWF_SHF", "maya", "assets", "prop", "body")
    plan = {"h_folder": os.path.join(asset, "scenes", "model", "scout"),
            "dest": os.path.join(asset, "scenes", "model", "scout", "body_scout_model_v001.ma"),
            "login": "scout", "root": SC}
    with tex.PublishedTextures(list(by.values()), plan):
        published = cmds.getAttr(ai + ".filename")
        folder = plan["textures"]["folder"]
    check("aiImage <udim>: published path keeps the token, tiles in the version folder",
          published.endswith("/body_scout_model_v001/body_Rough.<udim>.png")
          and published.startswith("$PIPE_SCRATCH/")
          and {"body_Rough.1001.png", "body_Rough.1002.png"} <= set(listing(folder)))
    cmds.delete(ai)
    cmds.connectAttr(f + ".outColor", mat + ".color", force=True)
    shutil.copy(PNG, os.path.join(painter, "lost.1001.png"))
    lost = cmds.shadingNode("aiImage", asTexture=True, name="lost_aiImage")
    cmds.setAttr(lost + ".filename", os.path.join(painter, "gone.<udim>.png")
                 .replace("\\", "/"), type="string")
    cmds.connectAttr(lost + ".outColorR", mat + ".diffuse")
    try:
        tex.collect([geo])
        check("aiImage <udim> with no tiles on disk: refused as missing", False)
    except api.PublishError as e:
        check("aiImage <udim> with no tiles on disk: refused as missing", "lost_aiImage" in str(e))
    cmds.delete(lost)
else:
    print("SKIP aiImage checks: Arnold isn't loaded")

# --- model .usd / .usdz ----------------------------------------------------
model_dir = os.path.join(base, "modelPub")
os.makedirs(model_dir)
usd = os.path.join(model_dir, "body_model_v001.usd")
usdz = out._usd([geo], usd, {})
check("model .usd: every tile copied to textures\\",
      listing(os.path.join(model_dir, "textures"))
      == ["body_BaseColor.1001.png", "body_BaseColor.1002.png"])
check("model .usd: points at the tile pattern relatively",
      asset_paths(usd) == ["./textures/body_BaseColor.<UDIM>.png"])
names = zipfile.ZipFile(usdz[0]).namelist()
check("model .usdz carries every tile",
      sum(n.endswith((".1001.png", ".1002.png")) for n in names) == 2)

# --- USD caches ------------------------------------------------------------
shot = os.path.join(H, "NWF_SHF", "maya", "sequences", "SEQ010", "SEQ010_010", "cache",
                    "usd", "anim", "scout")
os.makedirs(shot)


def cache(stem):
    path = os.path.join(shot, stem + ".usd")
    cmds.select(geo)
    cmds.mayaUSDExport(file=path.replace("\\", "/"), selection=True, shadingMode="useRegistry",
                       convertMaterialsTo=["UsdPreviewSurface"])
    return path, out.finish_cache_usd(path)


off, written = cache("SEQ010_010_body_anim_v001")
check("cache, off-pipe UDIM: every tile copied to <cache>_textures",
      [os.path.basename(w) for w in sorted(written)]
      == ["body_BaseColor.1001.png", "body_BaseColor.1002.png"])
check("... and the cache points at the pattern there",
      asset_paths(off) == ["./SEQ010_010_body_anim_v001_textures/body_BaseColor.<UDIM>.png"])

# Already published: the tiles on H and in Build's scratch copy.
rel = ["NWF_SHF", "maya", "assets", "prop", "body", "sourceimages", "scout", "body_scout_model_v002"]
for root in (os.path.join(H, *rel), os.path.join(SC, *(rel[:2] + ["publish"] + rel[2:]))):
    os.makedirs(root)
    for t in (1001, 1002):
        shutil.copy(PNG, os.path.join(root, "body_BaseColor.%d.png" % t))
cmds.setAttr(f + ".fileTextureName", os.path.join(root, "body_BaseColor.1001.png")
             .replace("\\", "/"), type="string")
on, written = cache("SEQ010_010_body_anim_v002")
check("cache, published UDIM: pointed at where it's published, nothing copied",
      not written and asset_paths(on) == [
          "../../../../../../../assets/prop/body/sourceimages/scout/body_scout_model_v002/"
          "body_BaseColor.<UDIM>.png"])

# --- Build finds every tile ------------------------------------------------
files, missing = build.usd_files(on)
check("Build: a cache's published UDIM tiles are all found on H",
      sorted(os.path.basename(p) for p in files[1:])
      == ["body_BaseColor.1001.png", "body_BaseColor.1002.png"] and not missing)
maya_dir = os.path.join(base, "buildS", "NWF_SHF", "maya")
dest, _ = build.copy_published(on, maya_dir)
pulled = os.path.join(maya_dir, "publish", *rel[2:])
check("Build: pulling the cache brings every tile to the publish folder",
      listing(pulled) == ["body_BaseColor.1001.png", "body_BaseColor.1002.png"])

print("\n%d/%d passed" % (sum(ok), len(ok)))
for root, dirs, fs in os.walk(base):
    for name in fs:
        os.chmod(os.path.join(root, name), stat.S_IWRITE)
shutil.rmtree(base, ignore_errors=True)
sys.stdout.flush()
os._exit(0 if all(ok) else 1)
