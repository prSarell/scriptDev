SHELF_NAME = "mpModel"
SHELF_VERSION = "1.0"
# The film pipeline installs an mpModel shelf of its own (shelfDev/mpModel),
# with these buttons on it too. install.py keeps that one if it's there.
BUTTONS = [
    {
        "label": "Rope",
        "tooltip": "Rope, Cable & Chain: builds ropes (twisted or braided), cables and chains to "
                   "a set length and thickness (1 unit = 1 cm), lying straight, coiled, in a "
                   "figure-eight, hanging from a hook or along a curve, with a slider from neat "
                   "to messy. Adds knots to ropes and joiners to cables and chains. Select one "
                   "made earlier and click Edit selected to change it.",
        "icon": "iconModelRope.png",
        "command": (
            "import importlib\n"
            "for _n in ('ropeGen_knots', 'ropeGen_core', 'ropeGen_api', 'ropeGen_ui'):\n"
            "    importlib.reload(importlib.import_module(_n))\n"
            "import ropeGen_ui\n"
            "ropeGen_ui.show()"
        ),
    },
    {
        "label": "Panels",
        "tooltip": "Panels & Windows: select an object, a NURBS surface or some faces and cover it in "
                   "sci-fi plating, riveted steel, container sides, corrugated iron or flat panels, with "
                   "bolts, trims and beams, and rows of industrial windows. Works on flat and curved "
                   "surfaces (1 unit = 1 cm), with sliders for overlap, randomness, messiness and wear. "
                   "Select panels made earlier and click Edit selected to change them.",
        "icon": "iconModelPanels.png",
        "command": (
            "import importlib\n"
            "for _n in ('panelGen_surface', 'panelGen_core', 'panelGen_api', 'panelGen_ui'):\n"
            "    importlib.reload(importlib.import_module(_n))\n"
            "import panelGen_ui\n"
            "panelGen_ui.show()"
        ),
    },
    {
        "label": "Frame",
        "tooltip": "Building Frame: select a low-poly building with its doors and windows and get its "
                   "structure: steel I-beams, riveted lattice iron, timber or box steel, with trusses or "
                   "rafters, rails, bracing and bolts. Can add rows of windows. Select a frame made "
                   "earlier to change it.",
        "icon": "iconModelFrame.png",
        "command": (
            "import importlib\n"
            "for _n in ('panelGen_surface', 'panelGen_core', 'panelGen_api', 'panelGen_ui', 'modelKit_beams',\n"
            "           'modelKit_scene', 'modelKit_ui', 'frameGen_core', 'frameGen_api', 'frameGen_ui'):\n"
            "    importlib.reload(importlib.import_module(_n))\n"
            "import frameGen_ui\n"
            "frameGen_ui.show()"
        ),
    },
    {
        "label": "Ladders",
        "tooltip": "Ladders, Stairs and Scaffolding: select an object or some of its walls and add a ladder, "
                   "stairs or scaffolding that fits its height. Building site, refinery, industrial "
                   "revolution, timber or sci-fi. Select two points to join them. Select one made earlier "
                   "to change it.",
        "icon": "iconModelLadders.png",
        "command": (
            "import importlib\n"
            "for _n in ('panelGen_surface', 'panelGen_core', 'panelGen_api', 'panelGen_ui', 'modelKit_beams',\n"
            "           'modelKit_plan', 'modelKit_scene', 'modelKit_ui', 'accessGen_core', 'accessGen_wear', 'accessGen_grow', 'accessGen_scaffold',\n"
            "           'accessGen_api', 'accessGen_ui'):\n"
            "    importlib.reload(importlib.import_module(_n))\n"
            "import accessGen_ui\n"
            "accessGen_ui.show()"
        ),
    },
    {
        "label": "Pipes",
        "tooltip": "Pipes and Ducts: select a surface or some of its faces and cover it in pipes, electrical "
                   "conduit or air conditioning ducts, with bends, supports, valves and vents. Select doors "
                   "and windows with it to go round them, or a curve to follow it. Select some made earlier "
                   "to change them.",
        "icon": "iconModelPipes.png",
        "command": (
            "import importlib\n"
            "for _n in ('panelGen_surface', 'panelGen_core', 'panelGen_api', 'panelGen_ui', 'modelKit_beams',\n"
            "           'modelKit_plan', 'modelKit_scene', 'modelKit_ui', 'frameGen_core', 'frameGen_api',\n"
            "           'pipeGen_route', 'pipeGen_core', 'pipeGen_api', 'pipeGen_ui'):\n"
            "    importlib.reload(importlib.import_module(_n))\n"
            "import pipeGen_ui\n"
            "pipeGen_ui.show()"
        ),
    },
]
