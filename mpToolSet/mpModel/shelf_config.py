SHELF_NAME = "mpModel"
SHELF_VERSION = "1.0"
# The film pipeline installs an mpModel shelf of its own (shelfDev/mpModel),
# with Rope on it too. install.py keeps that one if it's there.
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
]
