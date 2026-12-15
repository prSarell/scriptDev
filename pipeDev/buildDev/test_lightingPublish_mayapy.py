r"""Headless test for the Lighting publish (user, 2026-12-09): a shot's render
settings, AOVs and lights published to H, and built into any shot, giving
"the same result as using the lighting presets tool locally".

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/buildDev/test_lightingPublish_mayapy.py

Publishes with Publish's own code (publishTool_lighting, without ShotGrid or
the playblast) and builds with Build's, on throwaway folders in %TEMP%;
never touches the real drives or Maya prefs.
"""
import os, sys, json, stat, tempfile

import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds

DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(DEV, "publishDev"), os.path.join(DEV, "buildDev"),
                os.path.join(DEV, "lightingDev")]
import buildTool_api as api
import publishTool_lighting as pl
import renderPresets_api as rp
import pipeEnv

base = tempfile.mkdtemp(prefix="lightpub_")
H, S = os.path.join(base, "H"), os.path.join(base, "S")
FILM = "NWF_SHF"
_cfg = os.path.join(base, "pipeline_config.json")
api.pub._config_path = lambda: _cfg
api.pub.set_root(api.pub.H_DRIVE, H)
api.pub.set_root(api.pub.SCRATCH, S)
api.pub.save_config(dict(api.pub.load_config(), publish_as="scout"))
api.pub.artist_name = lambda login: "Scout Test"
os.environ[pipeEnv.VAR] = S         # what pipeEnv sets in Maya: $PIPE_SCRATCH
results = []


def check(name, ok):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name)


def make_shot(seq, shot):
    d = api.shot_folder(S, FILM, seq, shot)
    os.makedirs(os.path.join(d, "scenes"))
    open(os.path.join(d, "workspace.mel"), "w").write("")
    os.makedirs(os.path.join(api.shot_folder(H, FILM, seq, shot), "scenes"))
    return d


def save(shot_dir, dept, name):
    folder = os.path.join(shot_dir, "scenes", dept, "scout")
    if not os.path.isdir(folder):
        os.makedirs(folder)
    path = os.path.join(folder, name)
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    return path


SEQ_A, SHOT_A = "EAP_010", "EAP_010_010"
shot_a = make_shot(SEQ_A, SHOT_A)
shot_b = make_shot("EAP_020", "EAP_020_030")
hdri = os.path.join(base, "own_textures", "sky.exr")
os.makedirs(os.path.dirname(hdri))
open(hdri, "wb").write(b"not really an exr")


def light(kind, name):
    """A light, its transform called name."""
    return cmds.rename(cmds.shadingNode(kind, asLight=True), name)


def lighting_scene(samples=5):
    """A key light and an HDRI skydome, AA samples set."""
    cmds.file(new=True, force=True)
    rp.ensure_arnold()
    key = light("directionalLight", "keyLight")
    cmds.setAttr(cmds.listRelatives(key, shapes=True)[0] + ".intensity", 2.0)
    cmds.setAttr(key + ".rotateX", -40)
    dome = light("aiSkyDomeLight", "skyDome")
    tex = cmds.shadingNode("file", asTexture=True, name="skyHDRI")
    cmds.setAttr(tex + ".fileTextureName", hdri, type="string")
    shape = cmds.listRelatives(dome, shapes=True, fullPath=True)[0]
    cmds.connectAttr(tex + ".outColor", shape + ".color", force=True)
    cmds.setAttr("defaultArnoldRenderOptions.AASamples", samples)
    return save(shot_a, "lighting", "lightA_001.ma")


def publish(scene):
    plan = pl.plan_lighting(scene, H, S)
    with api.pub.Staged(plan, H, S, last=[plan["dest"]]):
        pl.write_lighting(plan, scene)
    return plan


# --- Publish -------------------------------------------------------------
scene = lighting_scene()
plan = publish(scene)
want = os.path.join(api.shot_folder(H, FILM, SEQ_A, SHOT_A), "scenes", "lighting", "scout",
                    "EAP_010_010_scout_lighting_v001.json")
check("published to the shot's scenes\\lighting\\<login>\\ on H, v001",
      os.path.normcase(plan["dest"]) == os.path.normcase(want) and os.path.isfile(want))
check("locked like every publish", not os.access(want, os.W_OK))
data = json.load(open(want))
check("holds the lights, render settings and who published it",
      sorted(l["name"] for l in data["lights"]) == ["keyLight", "skyDome"]
      and data["render"]["defaultArnoldRenderOptions"]["AASamples"] == 5
      and data["savedBy"] == "scout" and data["department"] == "lighting"
      and data["shot"] == SHOT_A and data["version"] == 1)
copied = os.path.join(api.shot_folder(H, FILM, SEQ_A, SHOT_A), "sourceimages", "scout",
                      "EAP_010_010_scout_lighting_v001", "sky.exr")
check("the HDRI travels with it, in the version's sourceimages folder", os.path.isfile(copied))
written = data["inputs"]["skyHDRI"]["attrs"]["fileTextureName"]
check("the published preset points at that copy through $PIPE_SCRATCH",
      written == "$PIPE_SCRATCH/NWF_SHF/maya/publish/sequences/EAP_010/EAP_010_010/"
                 "sourceimages/scout/EAP_010_010_scout_lighting_v001/sky.exr")
check("the working scene keeps its own HDRI path",
      os.path.normpath(cmds.getAttr("skyHDRI.fileTextureName")) == os.path.normpath(hdri))
check("nothing left in staging", not any(
    files for _, _, files in os.walk(os.path.join(S, api.pub.STAGING_FOLDER))))
plan2 = publish(scene)
check("publishing again: v002, v001 untouched",
      plan2["version"] == 2 and os.path.isfile(want))

cmds.setAttr("skyHDRI.fileTextureName", os.path.join(base, "gone.exr"), type="string")
try:
    publish(scene)
    refused = False
except api.pub.PublishError as e:
    refused = "gone.exr" in str(e)
check("a missing HDRI is refused, naming it", refused)
check("...and nothing was published", not os.path.isfile(want.replace("v001", "v003")))

# --- Build into another shot ------------------------------------------------
items = api.shot_items(H, FILM, SEQ_A, SHOT_A, "lighting")
lights = [p for p in items if p.get("kind") == "lights"]
check("Build lists the shot's lighting for Department Lighting, newest first",
      len(lights) == 1 and lights[0]["latest"] == "scout/v002"
      and lights[0]["from_shot"] == (SEQ_A, SHOT_A))
check("...and not for Animation",
      not [p for p in api.shot_items(H, FILM, SEQ_A, SHOT_A, "anim") if p.get("kind") == "lights"])
p = lights[0]

cmds.file(new=True, force=True)
rp.ensure_arnold()
fill = light("pointLight", "fillLight")
cmds.setAttr("defaultArnoldRenderOptions.AASamples", 1)
scene_b = save(shot_b, "anim", "b_001.ma")
check("not in the scene yet", api.scene_version(shot_b, p) is None)
asked = []
done, warning, _ = api.build_asset(shot_b, p, p["latest"],
                                   ask_extra=lambda extras, label: asked.append(extras) or "keep")
print("    " + "; ".join(done))
check("asks about the shot's own lights, as the presets tool does",
      asked == [["fillLight"]])
check("render settings applied", cmds.getAttr("defaultArnoldRenderOptions.AASamples") == 5)
check("lights made, the shot's own kept",
      cmds.objExists("keyLight") and cmds.objExists("skyDome") and cmds.objExists("fillLight"))
tex = (cmds.listConnections(cmds.listRelatives("skyDome", shapes=True)[0] + ".color",
                            source=True, destination=False) or [None])[0]
on_scratch = os.path.join(S, FILM, "maya", "publish", "sequences", SEQ_A, SHOT_A, "sourceimages",
                          "scout", "EAP_010_010_scout_lighting_v002", "sky.exr")
check("the skydome's HDRI is the publish's copy, pulled to scratch",
      tex and cmds.getAttr(tex + ".fileTextureName").startswith("$PIPE_SCRATCH/")
      and os.path.isfile(on_scratch))
check("Build remembers it's in the scene", api.scene_version(shot_b, p) == "scout/v002")

api.build_asset(shot_b, p, "scout/v001", ask_extra=lambda extras, label: "remove")
check("building again with Remove: the shot's own light goes",
      not cmds.objExists("fillLight") and api.scene_version(shot_b, p) == "scout/v001")

light("pointLight", "extraLight")
cmds.setAttr("defaultArnoldRenderOptions.AASamples", 2)
try:
    api.build_asset(shot_b, p, "scout/v002", ask_extra=lambda extras, label: None)
    cancelled = False
except api.BuildError:
    cancelled = True
check("Cancel: nothing applied", cancelled and cmds.objExists("extraLight")
      and cmds.getAttr("defaultArnoldRenderOptions.AASamples") == 2
      and api.scene_version(shot_b, p) == "scout/v001")


# --- Same result as the presets tool ---------------------------------------
def looks():
    preset = rp.capture("compare")
    return (preset["render"], preset["aovs"],
            sorted((l["name"], l["type"], json.dumps(l["attrs"], sort_keys=True),
                    [round(v, 4) for v in l["matrix"]]) for l in preset["lights"]))


published_preset = json.load(open(plan2["dest"]))
cmds.file(new=True, force=True)
rp.ensure_arnold()
save(shot_b, "lighting", "b_tool.ma")      # saved, like the built one (a saved scene
rp.apply(published_preset)                 # gets Maya's default surface shader)
by_tool = looks()
cmds.file(new=True, force=True)
rp.ensure_arnold()
save(shot_b, "lighting", "b_002.ma")
api.build_asset(shot_b, p, "scout/v002")
by_build = looks()
for a, b, what in zip(by_tool, by_build, ("render", "aovs", "lights")):
    if a != b:
        if what == "render":
            a, b = ({(n, k): v for n in x for k, v in x[n].items()} for x in (a, b))
            print("    differs: render", [(k, a.get(k), b.get(k)) for k in set(a) | set(b)
                                          if a.get(k) != b.get(k)][:8])
        else:
            print("    differs:", what)
check("Build gives the same lights and render settings as the presets tool",
      by_build == by_tool)

# The windows import (no Maya UI here: just that they load).
try:
    import publishTool_ui, buildTool_ui
    check("Publish and Build windows load",
          publishTool_ui.SHOT_PUBLISH.get("lighting") is True
          and ("lights", "Lights") in buildTool_ui.SHOT_ITEM_TYPES)
except Exception as e:
    check("Publish and Build windows load (%s)" % e, False)

print("\n%d/%d passed" % (sum(results), len(results)))
maya.standalone.uninitialize()
os._exit(0 if all(results) else 1)
