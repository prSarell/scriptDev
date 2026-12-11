# mpLighting shelf — lighting and render tools for the film pipeline
# (user, 2026-11-13). Staff testing only for now: NOT part of mpToolSet or
# studio4AnimToolset. Installed with the mpPipe shelf by
# pipeDev/pipelineInstaller (its tools use the pipe's own modules).

SHELF_NAME = "mpLighting"

# Reloaded in import order on each click, so a reinstall takes effect
# without restarting Maya (see shelfDev/mpPipe/shelf_config.py).
RELOAD_ORDER = ("publishTool_api", "publishTool_camera", "pipeEnv",
                "renderSub_api", "renderSub_flow", "scout_api", "renderSub_ui",
                "renderPresets_api", "renderPresets_ui", "backdropCard",
                "fbxExport", "gafferSend",
                "publishTool_anim", "shotRange")


def _command(module, call):
    return ("import importlib\n"
            "for _n in %r: importlib.reload(importlib.import_module(_n))\n"
            "import %s\n"
            "%s.%s()" % (RELOAD_ORDER, module, module, call))


BUTTONS = [
    {
        "label": "Set Range",
        "tooltip": "Set Range: set the timeline and Render Settings' start/end frame to this shot's frame range on ShotGrid (its length in the edit, from 1001). Works in a shot scene from the pipe, signed in to ShotGrid in pipingHot.",
        "icon": "iconSetRange.png",
        "command": _command("shotRange", "run"),
    },
    {
        "label": "renderSub",
        "tooltip": "renderSub: render the shot in the background (whole shot, a range, every "
                   "Nth frame or a frame list), review it in RV, then publish the frames to "
                   "the H drive and the movie to ShotGrid.",
        "icon": "iconRenderSub.png",
        "command": _command("renderSub_ui", "show"),
    },
    {
        "label": "Scout",
        "tooltip": "Scout: every render in a project in one window, outside Maya. Pause, "
                   "resume, kill or restart background renders, load frames in RV and "
                   "publish. Its render service runs renderSub's background renders, so "
                   "they carry on when Maya closes.",
        "icon": "iconScout.png",
        "command": _command("scout_api", "launch_window"),
    },
    {
        "label": "Presets",
        "tooltip": "Render Presets: save this shot's Arnold settings, AOVs and lights (names, "
                   "world positions and every setting) as a named preset, then apply it in any "
                   "other shot of the film.",
        "icon": "iconRenderPresets.png",
        "command": _command("renderPresets_ui", "show"),
    },
    {
        "label": "Backdrop",
        "tooltip": "Backdrop Card: turn the selected free image plane(s) into a renderable "
                   "card with the same image, size and world position. Unlit, seen by the "
                   "camera only (no shadows, reflections or bounce light). The image plane "
                   "is hidden, not deleted; run it again to rebuild the card. An image from "
                   "another project is copied into this project's sourceimages/backdrops.",
        "icon": "iconBackdropCard.png",
        "command": _command("backdropCard", "convert"),
    },
    {
        "label": "Gaffer",
        "tooltip": "Send to Gaffer: send what's selected (geometry, cameras, lights, with their "
                   "Arnold shaders, over the timeline) to Gaffer for lookdev and lighting, "
                   "and open your Gaffer file. Sending again carries on in it (press Reload "
                   "in Gaffer), or Start Again makes a new one. Goes to "
                   "<film>\\gaffer\\...\\<login>\\fromMaya.",
        "icon": "iconGaffer.png",
        "command": _command("gafferSend", "run"),
    },
]
