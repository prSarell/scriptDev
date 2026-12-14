# renderSub colour (2026-12-14): EXRs are scene-linear (driver Color Space
# Raw), the movie shows them through the scene's view, a driver that would
# bake the look in is refused at submit (Fix: Raw), and a render made that
# way gets its movie as rendered (no second curve). Makes real EXRs of known
# values with Arnold's oiiotool and real movies with RV's rvio.
# Run: mayapy test_renderSubColour_mayapy.py
import sys, os, shutil, tempfile, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("", "../publishDev", "../buildDev"):
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, sub)))
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import numpy as np
import PyOpenColorIO as ocio
import publishTool_api as pub
import renderSub_api as rs
ok = []
def check(label, cond): ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)
tmp = tempfile.mkdtemp(prefix="rs_colour_")

# --- the driver setting that bakes the look in --------------------------------
cmds.file(new=True, force=True)
rs.ensure_arnold()
cmds.colorManagementPrefs(e=True, outputTransformEnabled=False)
cmds.setAttr(rs.DRIVER + ".colorManagement", 2)
check("Use Output Transform with Maya's output transform off writes scene-linear EXRs",
      rs.baked_look() is None)
cmds.colorManagementPrefs(e=True, outputTransformEnabled=True)
check("... with it on, the look is baked in", rs.baked_look() == "Use Output Transform")
cmds.colorManagementPrefs(e=True, outputTransformEnabled=False)
cmds.setAttr(rs.DRIVER + ".colorManagement", 1)
check("Use View Transform always bakes it in", rs.baked_look() == "Use View Transform")
colour = rs.scene_colour()
check("the scene's colour settings are recorded for the movie",
      colour["enabled"] and colour["space"] == cmds.colorManagementPrefs(q=True, renderingSpaceName=True)
      and colour["view"] == cmds.colorManagementPrefs(q=True, viewName=True)
      and colour["display"] and colour["config"] and colour["baked"] == "Use View Transform")
ma = os.path.join(tmp, "baked.ma")
cmds.file(rename=ma); cmds.file(save=True, type="mayaAscii")
read = rs.colour_from_scene_file(ma)
check("a saved .ma says the same (renders from before render.json kept it)",
      read["baked"] == "Use View Transform" and read["view"] == colour["view"]
      and read["space"] == colour["space"] and read["display"] == colour["display"])
rs.fix_baked_look()
check("Fix sets the driver to Raw", rs.baked_look() is None
      and cmds.getAttr(rs.DRIVER + ".colorManagement") == 0)
cmds.file(save=True, type="mayaAscii")
check("... and the saved scene then reads as Raw", rs.colour_from_scene_file(ma)["baked"] == "")
mb = os.path.join(tmp, "binary.mb")
cmds.file(rename=mb); cmds.file(save=True, type="mayaBinary")
check("a .mb can't be read: None", rs.colour_from_scene_file(mb) is None)

# --- frames of known values ---------------------------------------------------
oiiotool = rs.find_oiiotool("2027")
check("Arnold's oiiotool is found", bool(oiiotool))
VALUE = (0.18, 0.5, 1.0)
def make_render(name, frames, colour):
    folder = os.path.join(tmp, name)
    os.makedirs(os.path.join(folder, rs.BEAUTY))
    prefix = "TST_%s" % name
    for f in frames:            # Arnold's way: tiled, compressed, RGBA
        subprocess.run([oiiotool, "--pattern", "constant:color=%g,%g,%g,1" % VALUE, "64x36", "4",
                        "--tile", "16", "16", "--compression", "zip", "-d", "float",
                        "-o", rs.frame_path(os.path.join(folder, rs.BEAUTY), prefix, f)], check=True)
    info = {"folder": folder, "prefix": prefix, "frames": frames, "size": [64, 36], "fps": 24,
            "maya": "2027", "scene": os.path.join(tmp, "gone.mb")}
    if colour is not None:
        info["colour"] = colour
    rs.write_info(folder, info)
    return info

info = make_render("raw", [1001, 1002, 1003], rs.scene_colour())
flat = os.path.join(tmp, "flat.exr")
subprocess.run([oiiotool, rs.frame_path(rs.frames_folder(info), info["prefix"], 1002), "--ch", "R,G,B",
                "--croptofull", "-d", "float", "--compression", "none", "--scanline", "-o", flat],
               check=True)
rgb = rs.read_exr_rgb(flat)
check("an EXR is read back exactly (any EXR, via oiiotool)",
      rgb.shape == (36, 64, 3) and np.allclose(rgb, VALUE, atol=1e-6))

mode, proc, words = rs.movie_colour(info)
cfg = ocio.Config.CreateFromFile(rs.DEFAULT_COLOUR["config"].replace(
    "<MAYA_RESOURCES>", rs._maya_resources("2027").replace("\\", "/")))
want = np.array([VALUE], dtype=np.float32)
cfg.getProcessor(ocio.DisplayViewTransform(src=info["colour"]["space"], display=info["colour"]["display"],
                                           view=info["colour"]["view"])).getDefaultCPUProcessor().applyRGB(want)
got = np.array([VALUE], dtype=np.float32); proc.applyRGB(got)
check("a Raw render's movie goes through the scene's view (OCIO)",
      mode == rs.OCIO and np.allclose(got, want) and info["colour"]["view"] in words)

def thumb_value(info):
    out = subprocess.run([oiiotool, rs.thumbnail_path(info), "--printstats"],
                         capture_output=True, text=True).stdout
    line = next(l for l in out.splitlines() if "Stats Avg" in l)
    return [float(v) for v in line.split(":")[1].split()[:3]]

if not pub.find_rvio():
    print("SKIP movies: RV's rvio isn't on this machine")
else:
    problem = rs.make_review_media(info)
    check("the movie and thumbnail are made, temp frames tidied",
          problem is None and os.path.isfile(rs.movie_path(info)) and os.path.isfile(rs.thumbnail_path(info))
          and not os.path.isdir(os.path.join(info["folder"], rs.MOVIE_TEMP))
          and info["movie_frames"] == [1001, 1002, 1003])
    expect = np.clip(want[0], 0, 1) * 255
    check("the thumbnail shows the view's colour (within JPEG error)",
          np.allclose(thumb_value(info), expect, atol=4))

    baked = make_render("baked", [1001, 1002], dict(rs.scene_colour(), baked="Use View Transform"))
    check("a render with the look baked in: as rendered", rs.movie_colour(baked)[0] == rs.AS_IS)
    rs.make_review_media(baked)
    check("... its thumbnail is the EXR's own values, no second curve",
          np.allclose(thumb_value(baked), np.clip(VALUE, 0, 1) * 255, atol=4)
          and "baked in" in baked["movie_colour"])

    old = make_render("old", [1001, 1002], None)
    check("an old render nobody can tell about: plain sRGB, as before",
          rs.movie_colour(old)[0] == rs.SRGB and "unknown" in rs.movie_colour(old)[2])
    off = make_render("off", [1001], dict(rs.scene_colour(), enabled=False))
    check("colour management off: plain sRGB", rs.movie_colour(off)[0] == rs.SRGB)
    bad = make_render("bad", [1001, 1002], dict(rs.scene_colour(), view="No Such View"))
    check("a view OCIO can't use: plain sRGB, and render.json says why",
          rs.movie_colour(bad)[0] == rs.SRGB and "No Such View" in rs.movie_colour(bad)[2])

    os.remove(rs.movie_path(info))
    again, problem = rs.remake_movie(info["folder"])
    check("Remake Movie makes it again and records how",
          problem is None and os.path.isfile(rs.movie_path(info))
          and rs.read_info(info["folder"])["movie_colour"] == again["movie_colour"]
          and again["colour"]["view"] in again["movie_colour"])

# --- plan_render records the colour -------------------------------------------
cmds.file(new=True, force=True)
rs.ensure_arnold()
film = os.path.join(tmp, "RST_TST", "maya", "sequences", "SEQ010", "SEQ010_010")
os.makedirs(os.path.join(film, "scenes", "lighting", "tester"))
cam = cmds.camera()[0]
ctx = {"shot": "SEQ010_010", "seq": "SEQ010", "film": "RST_TST", "login": "tester",
       "local": os.path.join(film, "images", "lighting", "tester"), "h": os.path.join(tmp, "H"),
       "shot_project": film}
planned = rs.plan_render(ctx, os.path.join(film, "scenes", "lighting", "tester", "a.ma"), [1], cam)
check("every new render keeps its colour settings in render.json",
      rs.read_info(planned["folder"])["colour"] == rs.scene_colour())

shutil.rmtree(tmp, ignore_errors=True)
print("\n%d/%d passed" % (sum(ok), len(ok)))
os._exit(0 if all(ok) else 1)
