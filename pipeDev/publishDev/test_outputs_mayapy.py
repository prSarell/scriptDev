# Output files for other software (user, 2026-10-30): a Modeling publish can
# also write ABC, USD, FBX and OBJ, ticked per row. They're made from the
# published copy and go in <published name>_exports\ beside the .ma,
# carrying their textures (FBX embedded, USDZ packed, OBJ + textures\). Each
# asset remembers its ticks on H. A failed export fails the publish.
# Run: mayapy test_outputs_mayapy.py
import sys, os, json, zipfile, shutil, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PySide6 import QtWidgets, QtGui, QtCore
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import publishTool_api as api
import publishTool_textures as tex
import publishTool_outputs as out
api.artist_name = lambda login: "Test Person"      # no ShotGrid in the test

ok = []
def check(label, cond):
    ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

base = tempfile.mkdtemp(prefix="outputs_")
FILM = "NWF_SHF"
H = os.path.join(base, "H")
asset_h = os.path.join(H, FILM, "maya", "assets", "prop", "rock")
work = os.path.join(base, "scratch", FILM, "maya", "assets", "prop", "rock")
os.makedirs(os.path.join(work, "sourceimages")); os.makedirs(os.path.join(work, "scenes"))
png = os.path.join(work, "sourceimages", "moss.png")
img = QtGui.QImage(16, 16, QtGui.QImage.Format_RGB32); img.fill(0x55aa33); img.save(png)


def rock_scene():
    cmds.file(new=True, force=True)
    grp = cmds.group(empty=True, name="rock_grp")
    geo = cmds.parent(cmds.polyCube(name="rock_geo")[0], grp)[0]
    mat = cmds.shadingNode("lambert", asShader=True, name="rockMat")
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="rockMatSG")
    cmds.connectAttr(mat + ".outColor", sg + ".surfaceShader")
    cmds.sets(geo, edit=True, forceElement=sg)
    f = cmds.shadingNode("file", asTexture=True, name="moss_file")
    cmds.setAttr(f + ".fileTextureName", png.replace("\\", "/"), type="string")
    cmds.connectAttr(f + ".outColor", mat + ".color")
    scene = os.path.join(work, "scenes", "rock_work.ma")
    cmds.file(rename=scene); cmds.file(save=True, type="mayaAscii")
    return scene


def plan_for(version, formats):
    h_folder = os.path.join(asset_h, "scenes", "scout")
    os.makedirs(h_folder, exist_ok=True)
    return {"dest": os.path.join(h_folder, "rock_scout_model_v%03d.ma" % version),
            "h_folder": h_folder, "ext": ".ma", "asset": "rock", "asset_type": "prop",
            "code": "model", "version": version, "login": "scout", "film": FILM,
            "sg_asset": {"id": 1}, "outputs": formats, "root": os.path.join(base, "scratch")}


# --- all four, from a textured model ----------------------------------------
scene = rock_scene()
plan = plan_for(1, out.FORMAT_KEYS)
api.export_model_to_h_drive(["rock_grp"], plan, scene, tex.collect(["rock_grp"]))
folder = out.folder_of(plan["dest"])
stem = "rock_scout_model_v001"
check("exports folder beside the .ma: rock_scout_model_v001_exports",
      os.path.isdir(folder) and os.path.basename(folder) == stem + "_exports")
check("ABC, USD + USDZ, FBX, OBJ written", all(os.path.isfile(os.path.join(folder, stem + e))
                                             for e in (".abc", ".usd", ".usdz", ".fbx", ".obj", ".mtl")))
check("recorded for the ShotGrid note", len(plan["outputs_written"]) == 5)
check("USDZ carries the texture", any(n.endswith("moss.png") for n in
                                      zipfile.ZipFile(os.path.join(folder, stem + ".usdz")).namelist()))
check("FBX embeds the texture", b"moss.png" in open(os.path.join(folder, stem + ".fbx"), "rb").read()
      and os.path.getsize(os.path.join(folder, stem + ".fbx")) > os.path.getsize(png))
mtl = open(os.path.join(folder, stem + ".mtl")).read()
check("OBJ: texture copied to textures\\ and the .mtl points there",
      os.path.isfile(os.path.join(folder, "textures", "moss.png")) and "textures/moss.png" in mtl)
check("all read-only, like the publish",
      not any(os.access(os.path.join(d, n), os.W_OK) for d, _, ns in os.walk(folder) for n in ns))
check("working scene's texture path put back",
      cmds.getAttr("moss_file.fileTextureName") == png.replace("\\", "/"))

# --- an unlit surfaceShader (the environment's sky, 2026-11-30: grey in USD) -
scene = rock_scene()
sky = cmds.parent(cmds.polyPlane(name="sky_geo")[0], "rock_grp")[0]
ss = cmds.shadingNode("surfaceShader", asShader=True, name="sky_SS")
ssg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="sky_SG")
cmds.connectAttr(ss + ".outColor", ssg + ".surfaceShader")
cmds.sets(sky, edit=True, forceElement=ssg)
sf = cmds.shadingNode("file", asTexture=True, name="sky_file")
cmds.setAttr(sf + ".fileTextureName", png.replace("\\", "/"), type="string")
cmds.connectAttr(sf + ".outColor", ss + ".outColor")
cmds.file(save=True, type="mayaAscii")
plan = plan_for(5, ["usd"])
api.export_model_to_h_drive(["rock_grp"], plan, scene, tex.collect(["rock_grp"]))
from pxr import Usd, UsdShade
stage = Usd.Stage.Open(os.path.join(out.folder_of(plan["dest"]), "rock_scout_model_v005.usd"))


def surface_of(name):
    mat = [UsdShade.Material(p) for p in stage.Traverse()
           if p.IsA(UsdShade.Material) and p.GetName() == name][0]
    src = mat.GetSurfaceOutput().GetConnectedSources()[0][0].source
    return UsdShade.Shader(src.GetPrim())


sky_surface = surface_of("sky_SG")
emit = sky_surface.GetInput("emissiveColor").GetConnectedSources()[0]
check("USD: the unlit sky's surface is a UsdPreviewSurface, not the bare texture",
      sky_surface.GetIdAttr().Get() == "UsdPreviewSurface")
check("USD: ... its texture drives the emission, black diffuse (unlit)",
      emit and UsdShade.Shader(emit[0].source.GetPrim()).GetIdAttr().Get() == "UsdUVTexture"
      and emit[0].sourceName == "rgb"
      and tuple(sky_surface.GetInput("diffuseColor").Get()) == (0.0, 0.0, 0.0))
check("USD: a lit material is left as the exporter made it",
      surface_of("rockMatSG").GetIdAttr().Get() == "UsdPreviewSurface"
      and not surface_of("rockMatSG").GetInput("emissiveColor"))

cmds.file(new=True, force=True)
cmds.loadPlugin("AbcImport", quiet=True)
cmds.AbcImport(os.path.join(folder, stem + ".abc").replace("\\", "/"), mode="import")
check("ABC holds the model", cmds.objExists("rock_geo"))

# --- none ticked: no folder ---------------------------------------------------
scene = rock_scene()
plan = plan_for(2, [])
api.export_model_to_h_drive(["rock_grp"], plan, scene, tex.collect(["rock_grp"]))
check("nothing ticked: no exports folder", not os.path.exists(out.folder_of(plan["dest"])))

# --- a failed export fails the publish, nothing left on H ---------------------
scene = rock_scene()
plan = plan_for(3, ["abc", "fbx"])
real_fbx = out.WRITERS["fbx"]
out.WRITERS["fbx"] = lambda roots, path, textures: (_ for _ in ()).throw(RuntimeError("disk full"))
try:
    api.export_model_to_h_drive(["rock_grp"], plan, scene, tex.collect(["rock_grp"]))
    check("FBX failure -> publish refused", False)
except api.PublishError as e:
    check("FBX failure -> publish refused, says which", "FBX export failed" in str(e))
out.WRITERS["fbx"] = real_fbx
check("... no .ma, no exports folder, no textures left on H",
      not os.path.exists(plan["dest"]) and not os.path.exists(out.folder_of(plan["dest"]))
      and not os.path.exists(tex.texture_folder(plan)))

# --- an exporter that won't load stops it before anything ---------------------
real = out.PLUGINS["usd"]
out.PLUGINS["usd"] = "noSuchPlugin_pipeTest"
try:
    out.check(["usd"])
    check("exporter that won't load -> refused", False)
except api.PublishError as e:
    check("exporter that won't load -> refused, names it", "USD" in str(e))
out.PLUGINS["usd"] = real

# --- each asset remembers ------------------------------------------------------
check("nothing remembered yet", out.remembered(H, FILM, "prop", "rock") == [])
out.remember(H, FILM, "prop", "rock", ["fbx", "abc"])
check("remembered on H, in format order",
      out.remembered(H, FILM, "prop", "rock") == ["abc", "fbx"]
      and os.path.isfile(os.path.join(asset_h, "data", "publish", "outputs.json")))

# --- the publish list: a tick per format, Modeling rows only -------------------
import publishTool_ui as ui
api.save_config = lambda *a, **k: None
PARENT = QtWidgets.QWidget()
w = ui.PublishToolUI(PARENT)
w._roots = lambda: (H, os.path.join(base, "scratch"))
w.picker.set_films([FILM], FILM)
headers = [w.table.horizontalHeaderItem(i).text() for i in range(w.table.columnCount())]
check("columns: ... Publishes as, ABC, USD, FBX, OBJ",
      headers[4:] == ["Publishes as", "ABC", "USD", "FBX", "OBJ"])
w._rows = [{"asset_type": "prop", "asset": "rock", "code": "model", "objects": [], "uuids": [],
            "checked": True, "outputs": w._remembered_outputs("prop", "rock")},
           {"asset_type": "character", "asset": "scout", "code": "rig", "objects": [],
            "uuids": [], "checked": True, "outputs": []}]
w._render_table()
ticks = lambda r: [w.table.item(r, ui.OUTPUT_COLUMN + i).checkState() == QtCore.Qt.Checked
                   for i in range(4)]
check("a Modeling row starts with what the asset remembers (ABC, FBX)",
      ticks(0) == [True, False, True, False])
check("a Rigging row has no ticks", w.table.item(1, ui.OUTPUT_COLUMN).text() == "-"
      and not (w.table.item(1, ui.OUTPUT_COLUMN).flags() & QtCore.Qt.ItemIsUserCheckable))
w.table.item(0, ui.OUTPUT_COLUMN + 1).setCheckState(QtCore.Qt.Checked)
check("ticking USD adds it to the row", w._rows[0]["outputs"] == ["abc", "usd", "fbx"])

# --- a USD cache whose preview and Arnold materials collided (2026-12-01) ---
# GUI Maya with Arnold writes both onto the same shader prims, Arnold's wins:
# the material's surface pointed at an Arnold lambert (no viewport textures).
_d = tempfile.mkdtemp(prefix="collide_")
_cache, _prev = os.path.join(_d, "c.usda"), os.path.join(_d, "p.usda")
open(_cache, "w").write("""#usda 1.0
def Mesh "ball" {}
def Scope "mtl" {
    def Material "paintSG" {
        token outputs:arnold:surface.connect = </mtl/paintSG/paint.outputs:out>
        token outputs:surface.connect = </mtl/paintSG/paint.outputs:surface>
        def Shader "paint" {
            uniform token info:id = "arnold:lambert"
            color3f inputs:Kd_color.connect = </mtl/paintSG/paintFile.outputs:rgb>
            token outputs:out
            token outputs:surface
        }
        def Shader "paintFile" {
            uniform token info:id = "arnold:image"
            float3 outputs:rgb
        }
    }
}
""")
open(_prev, "w").write("""#usda 1.0
def Scope "mtl" {
    def Material "paintSG" {
        token outputs:surface.connect = </mtl/paintSG/paint.outputs:surface>
        def Shader "paint" {
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor.connect = </mtl/paintSG/paintFile.outputs:rgb>
            token outputs:surface
        }
        def Shader "paintFile" {
            uniform token info:id = "UsdUVTexture"
            asset inputs:file = @paint.png@
            float3 outputs:rgb
        }
    }
}
""")
check("collided materials: the preview network is merged in",
      out.add_preview_materials(_cache, _prev) == ["paintSG"])
_st = Usd.Stage.Open(_cache)
_m = UsdShade.Material(_st.GetPrimAtPath("/mtl/paintSG"))
_surf = _m.GetSurfaceOutput().GetConnectedSources()[0][0].source.GetPrim()
_tex = UsdShade.Shader(_surf).GetInput("diffuseColor").GetConnectedSources()[0][0].source.GetPrim()
check("... surface -> its own UsdPreviewSurface, texture wired inside preview/",
      str(_surf.GetPath()) == "/mtl/paintSG/preview/paint"
      and UsdShade.Shader(_surf).GetIdAttr().Get() == "UsdPreviewSurface"
      and str(_tex.GetPath()) == "/mtl/paintSG/preview/paintFile")
_ai = _m.GetOutput("arnold:surface").GetConnectedSources()[0][0].source.GetPrim()
check("... and Arnold's material is untouched",
      str(_ai.GetPath()) == "/mtl/paintSG/paint"
      and UsdShade.Shader(_ai).GetIdAttr().Get() == "arnold:lambert")
check("... a second run changes nothing (already a preview surface)",
      out.add_preview_materials(_cache, _prev) == [])
# The two exports can name a material differently (Scout's lambert3SG2 in the
# Arnold pass is lambert3SG1 in the preview pass): matched by the mesh.
_cache2, _prev2 = os.path.join(_d, "c2.usda"), os.path.join(_d, "p2.usda")
open(_cache2, "w").write("""#usda 1.0
def Mesh "boot" (prepend apiSchemas = ["MaterialBindingAPI"]) {
    rel material:binding = </mtl/bootSG2>
}
def Scope "mtl" {
    def Material "bootSG2" {
        token outputs:arnold:surface.connect = </mtl/bootSG2/boot.outputs:out>
        def Shader "boot" {
            uniform token info:id = "arnold:lambert"
            token outputs:out
        }
    }
}
""")
open(_prev2, "w").write("""#usda 1.0
def Mesh "boot" (prepend apiSchemas = ["MaterialBindingAPI"]) {
    rel material:binding = </mtl/bootSG1>
}
def Scope "mtl" {
    def Material "bootSG1" {
        token outputs:surface.connect = </mtl/bootSG1/boot.outputs:surface>
        def Shader "boot" {
            uniform token info:id = "UsdPreviewSurface"
            token outputs:surface
        }
    }
}
""")
check("a material named differently in the preview pass: found through its mesh",
      out.add_preview_materials(_cache2, _prev2) == ["bootSG2"])
_st2 = Usd.Stage.Open(_cache2)
_m2 = UsdShade.Material(_st2.GetPrimAtPath("/mtl/bootSG2"))
check("... its surface -> the preview network under it",
      str(_m2.GetSurfaceOutput().GetConnectedSources()[0][0].source.GetPath())
      == "/mtl/bootSG2/preview/boot")
# Arnold's pass binds a face set under the mesh, which the preview pass
# doesn't have (Scout's boots, hair, dress in GUI Maya): the mesh's binding.
_cache3, _prev3 = os.path.join(_d, "c3.usda"), os.path.join(_d, "p3.usda")
open(_cache3, "w").write("""#usda 1.0
def Mesh "dress" (prepend apiSchemas = ["MaterialBindingAPI"]) {
    rel material:binding = </mtl/dressSG1>
    def GeomSubset "subset" (prepend apiSchemas = ["MaterialBindingAPI"]) {
        rel material:binding = </mtl/dressSG2>
    }
}
def Scope "mtl" {
    def Material "dressSG1" {
        token outputs:surface.connect = </mtl/dressSG1/dress.outputs:surface>
        def Shader "dress" {
            uniform token info:id = "UsdPreviewSurface"
            token outputs:surface
        }
    }
    def Material "dressSG2" {
        token outputs:arnold:surface.connect = </mtl/dressSG2/dress.outputs:out>
        def Shader "dress" {
            uniform token info:id = "arnold:lambert"
            token outputs:out
        }
    }
}
""")
open(_prev3, "w").write("""#usda 1.0
def Mesh "dress" (prepend apiSchemas = ["MaterialBindingAPI"]) {
    rel material:binding = </mtl/dressSG1>
}
def Scope "mtl" {
    def Material "dressSG1" {
        token outputs:surface.connect = </mtl/dressSG1/dress.outputs:surface>
        def Shader "dress" {
            uniform token info:id = "UsdPreviewSurface"
            token outputs:surface
        }
    }
}
""")
check("a face set bound to Arnold's copy: found through its mesh in the preview pass",
      out.add_preview_materials(_cache3, _prev3) == ["dressSG2"])
_st3 = Usd.Stage.Open(_cache3)
_m3 = UsdShade.Material(_st3.GetPrimAtPath("/mtl/dressSG2"))
check("... the face set's material now has a viewport surface",
      str(_m3.GetSurfaceOutput().GetConnectedSources()[0][0].source.GetPath())
      == "/mtl/dressSG2/preview/dress")
# An unlit sky (Maya surfaceShader + file) with Arnold loaded (fieldB's sky,
# SEQ010_010 anim v004, 2026-12-10): Arnold's pass overwrites the file prim
# with arnold:image, and the preview pass wires the material's surface
# straight to its UsdUVTexture, which isn't a surface. Neither fix took it
# (the sky came into Lighting grey): the preview side gets the unlit
# UsdPreviewSurface first, then it's merged in like any other.
_cache4, _prev4 = os.path.join(_d, "c4.usda"), os.path.join(_d, "p4.usda")
open(_cache4, "w").write("""#usda 1.0
def Mesh "sky" (prepend apiSchemas = ["MaterialBindingAPI"]) {
    rel material:binding = </mtl/skySG>
}
def Scope "mtl" {
    def Material "skySG" {
        token outputs:arnold:surface.connect = </mtl/skySG/skySS.outputs:out>
        token outputs:surface.connect = </mtl/skySG/skyFile.outputs:surface>
        def Shader "skySS" {
            uniform token info:id = "arnold:standard_surface"
            color3f inputs:emission_color.connect = </mtl/skySG/skyFile.outputs:out>
            token outputs:out
        }
        def Shader "skyFile" {
            uniform token info:id = "arnold:image"
            asset inputs:filename = @sky.png@
            color3f outputs:out
            token outputs:surface
        }
    }
}
""")
open(_prev4, "w").write("""#usda 1.0
def Mesh "sky" (prepend apiSchemas = ["MaterialBindingAPI"]) {
    rel material:binding = </mtl/skySG>
}
def Scope "mtl" {
    def Material "skySG" {
        token outputs:surface.connect = </mtl/skySG/skyFile.outputs:surface>
        def Shader "skyFile" {
            uniform token info:id = "UsdUVTexture"
            asset inputs:file = @sky.png@
            float3 outputs:rgb
            token outputs:surface
        }
    }
}
""")
check("an unlit sky with Arnold loaded: the preview pass's sky is merged in",
      out.add_preview_materials(_cache4, _prev4) == ["skySG"])
_st4 = Usd.Stage.Open(_cache4)
_m4 = UsdShade.Material(_st4.GetPrimAtPath("/mtl/skySG"))
_surf4 = _m4.GetSurfaceOutput().GetConnectedSources()[0][0].source.GetPrim()
_em4 = UsdShade.Shader(_surf4).GetInput("emissiveColor").GetConnectedSources()[0][0].source.GetPrim()
check("... surface -> an unlit UsdPreviewSurface, the sky texture as its emission",
      str(_surf4.GetPath()) == "/mtl/skySG/preview/unlit"
      and UsdShade.Shader(_surf4).GetIdAttr().Get() == "UsdPreviewSurface"
      and str(_em4.GetPath()) == "/mtl/skySG/preview/skyFile"
      and UsdShade.Shader(_em4).GetIdAttr().Get() == "UsdUVTexture")
check("... and Arnold's sky is untouched",
      str(_m4.GetOutput("arnold:surface").GetConnectedSources()[0][0].source.GetPath())
      == "/mtl/skySG/skySS")

print("\n%d/%d passed" % (sum(ok), len(ok)))
shutil.rmtree(base, ignore_errors=True)
