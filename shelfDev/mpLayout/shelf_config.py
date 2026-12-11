# mpLayout shelf — layout tools for the film pipeline (user, 2026-10-23).
# Staff testing only for now: NOT part of mpToolSet or studio4AnimToolset.
# Installed with the mpPipe shelf by pipeDev/pipelineInstaller (its tools
# use the pipe's own modules, e.g. publishTool_env's set names).

SHELF_NAME = "mpLayout"

# Reloaded in import order on each click, so a reinstall takes effect
# without restarting Maya (see shelfDev/mpPipe/shelf_config.py).
RELOAD_ORDER = ("publishTool_api", "publishTool_textures", "publishTool_env",
                "layoutTool_env",
                "publishTool_camera", "publishTool_anim", "shotRange", "layoutTool_snap")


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
        "label": "Snap",
        "tooltip": "Snap to Surface: select the objects, then the surface last. Drops each "
                   "object onto it (or to its closest point), with the Translate and Rotate "
                   "axes you tick, in world or object space. Rotate tilts the object's up "
                   "axis to the surface. E.g. grass clumps onto the ground.",
        "icon": "iconSnapSurface.png",
        "command": _command("layoutTool_snap", "run"),
    },
    {
        "label": "Env Sets",
        "tooltip": "Environment Sets: make the empty environment groups and sets "
                   "(landscape, buildings, sky) with the names Publish checks. "
                   "Then put what you want published into the groups.",
        "icon": "iconLayoutEnvSets.png",
        "command": _command("layoutTool_env", "run"),
    },
]
