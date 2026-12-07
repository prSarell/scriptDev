SHELF_NAME = "mpAnim"
SHELF_VERSION = "1.1"

# Scripts from metahuman_facial_transfer/ — deployed flat to ~/maya/scripts/.
METAHUMAN_SCRIPTS = [
    "metahuman_facial_transfer_25.py",
    "metahuman_api_25.py",
]

# Scripts deployed to ~/maya/scripts/ but with no shelf button.
# Listed as filenames inside tools/ or multitool/.
EXTRA_SCRIPTS = [
    "mpAnimConfig.py",
    "shortCuts.py",
    "shotgridConnect.py",
]

# Scripts from timeManagementDev/jiffyScheduleDev/ — deployed flat to ~/maya/scripts/.
JIFFYSCHEDULE_SCRIPTS = [
    "jiffySchedule.py",
]

# Scripts from timeManagementDev/jiffyPomoDev/ — all deployed flat to ~/maya/scripts/.
JIFFYPOMO_SCRIPTS = [
    "Jiffypomo.py",
    "jiffyUtils.py",
    "jiffyDialogs.py",
    "jiffyWidgets.py",
    "jiffyPromptsTab.py",
    "jiffyNotepadTab.py",
    "jiffyPomoTab.py",
    "jiffySummaryTab.py",
    "jiffySettingsTab.py",
]

# Scripts from simDev/ — deployed flat to ~/maya/scripts/.
SIMTOOL_SCRIPTS = [
    "tmClothSimToolDev/tlmClothChain.py",
    "tmParticleSimToolDev/tlmParticleChain.py",
]

# Scripts from animDev/ root — deployed flat to ~/maya/scripts/.
ANIMDEV_SCRIPTS = [
    "toggleShotCam.py",
    "smoothTool/smoothTool_api.py",
    "smoothTool/smoothTool_fkchain.py",
    "smoothTool/smoothTool_ui.py",
]

# Scripts from animDev/multiTool/ — all deployed flat to ~/maya/scripts/.
MULTITOOL_SCRIPTS = [
    "multiTool.py",
    "mtSnap.py",
    "mtConstraints.py",
    "mtAimRig.py",
    "mtCycleKeys.py",
    "mtGravity.py",
    "mtBallistics.py",
    "mtRefPlane.py",
    "mtWSBake.py",
    "mtOSBake.py",
    "mtFromToBake.py",
    "mtBakeDown.py",
    "mtTips.py",
    "mtPanic.py",
]

# Each entry defines one shelf button.
# Fields:
#   label   : short text under the button (keep under ~10 chars)
#   tooltip : text shown on hover
#   icon    : Maya built-in icon filename (e.g. "commandButton.png", "render.png")
#   script  : filename inside tools/ — will be copied to ~/maya/scripts/
#   command : Python string executed when the button is clicked
BUTTONS = [
    {
        "label": "multiTool",
        "tooltip": "Open multiTool — animation utilities: snap, constraints, bake, gravity, ballistics, and more",
        "icon": "iconMultiTool.png",
        "command": (
            "import importlib, sys\n"
            "for _m in [k for k in sys.modules if k.startswith('mt') or k == 'multiTool']:\n"
            "    del sys.modules[_m]\n"
            "import multiTool\n"
            "multiTool.show()"
        ),
    },
    {
        "label": "Playblast",
        "tooltip": "Open the Playblast Manager — creates versioned JPEG sequences with burn-ins",
        "icon": "playblast.png",
        "script": "pbTool.py",
        "command": (
            "import importlib\n"
            "import pbTool\n"
            "importlib.reload(pbTool)\n"
            "pbTool.show_pbTool()"
        ),
    },
    {
        "label": "Shot Submit",
        "tooltip": "Open shotSub — playblast + publish to ShotGrid for review",
        "icon": "playblast.png",
        "script": "shotSub.py",
        "command": (
            "import importlib\n"
            "import shotSub\n"
            "importlib.reload(shotSub)\n"
            "shotSub.show_shotSub()"
        ),
    },
    {
        # A pipe tool (pipeDev/buildDev/shotRange.py, installed by the mpPipe
        # installer, not copied from here): without the pipe it says so.
        "label": "Set Range",
        "tooltip": "Set Range: set the timeline and Render Settings' start/end frame to this "
                   "shot's frame range on ShotGrid (its length in the edit, from 1001). Needs "
                   "the pipe tools and a shot scene from the pipe.",
        "icon": "iconSetRange.png",
        "command": (
            "import importlib\n"
            "try:\n"
            "    import shotRange\n"
            "except ImportError:\n"
            "    import maya.cmds as cmds\n"
            "    cmds.confirmDialog(title='Set Range', button=['OK'], message="
            "'Set Range needs the pipe tools (mpPipe) installed.')\n"
            "else:\n"
            "    for _n in ('publishTool_api', 'publishTool_camera', 'publishTool_anim', 'shotRange'):\n"
            "        importlib.reload(importlib.import_module(_n))\n"
            "    shotRange.run()"
        ),
    },
    {
        "label": "CamPreset",
        "tooltip": "Open the Camera Preset Manager — save and apply named camera/render presets",
        "icon": "iconCamPreset.png",
        "script": "ps_cam_preset_simple.py",
        "command": (
            "import importlib\n"
            "import ps_cam_preset_simple as ps\n"
            "importlib.reload(ps)\n"
            "ps.show()"
        ),
    },
    {
        "label": "ClothChain",
        "tooltip": "Open the Cloth Chain Sim tool — build and control nCloth chain rigs",
        "icon": "iconClothChain.png",
        "command": (
            "import importlib\n"
            "import tlmClothChain\n"
            "importlib.reload(tlmClothChain)\n"
            "import maya.cmds as cmds\n"
            "run = tlmClothChain.SimClothRig()\n"
            "cmds.evalDeferred(run.UI)"
        ),
    },
    {
        "label": "ParticleChain",
        "tooltip": "Open the Particle Chain Sim tool — build and control nHair/nucleus dynamics chains",
        "icon": "iconParticleChain.png",
        "command": (
            "import importlib\n"
            "import tlmParticleChain\n"
            "importlib.reload(tlmParticleChain)\n"
            "import maya.cmds as cmds\n"
            "run = tlmParticleChain.SimParticleRig()\n"
            "cmds.evalDeferred(run.UI)"
        ),
    },
    {
        "label": "StudioLib",
        "tooltip": "Open Studio Library — animation pose and clip manager",
        "icon": "iconStudioLib.png",
        "command": (
            "import importlib\n"
            "import studiolibrary\n"
            "importlib.reload(studiolibrary)\n"
            "studiolibrary.main()"
        ),
    },
    {
        "label": "JiffyPomo",
        "tooltip": "Open JiffyPomo — Pomodoro timer and task tracker for Maya artists",
        "icon": "iconJiffy.png",
        "command": (
            "import sys\n"
            "for _m in [k for k in sys.modules if k.startswith('jiffy') or k == 'Jiffypomo']:\n"
            "    del sys.modules[_m]\n"
            "import Jiffypomo\n"
            "Jiffypomo.run_jiffypomo()"
        ),
    },
    {
        "label": "JiffySched",
        "tooltip": "Open JiffySchedule — production schedule and asset tracker for Maya artists",
        "icon": "iconJiffySchedule.png",
        "command": "import jiffySchedule; jiffySchedule.run_jiffyschedule()",
    },
    {
        "label": "shortCuts",
        "tooltip": "Open shortCuts — manage and switch hotkey presets per workflow",
        "icon": "iconShortCuts.png",
        "script": "shortCuts.py",
        "command": (
            "import importlib\n"
            "import shortCuts\n"
            "importlib.reload(shortCuts)\n"
            "shortCuts.show()"
        ),
    },
    {
        "label": "PbTempo",
        "tooltip": "Open Playback Tempo Tool — keyframe variable playback speed across a shot and bake the result into rig animation",
        "icon": "iconPbTempo.png",
        "script": "PlaybackTempoTool.py",
        "command": (
            "import importlib\n"
            "import PlaybackTempoTool\n"
            "importlib.reload(PlaybackTempoTool)\n"
            "PlaybackTempoTool.show()"
        ),
    },
    {
        "label": "SmoothTool",
        "tooltip": "Open Smooth Tool — smooth animation curves on NURBS controls with blend and aim-rig baking",
        "icon": "iconSmoothTool.png",
        "script": "smoothTool.py",
        "command": (
            "import importlib\n"
            "import smoothTool_api, smoothTool_fkchain, smoothTool_ui\n"
            "importlib.reload(smoothTool_api)\n"
            "importlib.reload(smoothTool_fkchain)\n"
            "importlib.reload(smoothTool_ui)\n"
            "smoothTool_ui.show()"
        ),
    },
    {
        "label": "MHTransfer",
        "tooltip": "Open Metahuman Facial Transfer — retarget Unreal facial animation to Maya",
        "icon": "iconMetahuman.png",
        "command": (
            "import importlib\n"
            "import metahuman_facial_transfer_25 as mh\n"
            "importlib.reload(mh)\n"
            "mh.UI()"
        ),
    },
]
