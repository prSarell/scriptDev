# mpModel shelf — modelling tools for the film pipeline (user, 2026-10-30).
# Staff testing only for now: NOT part of mpToolSet or studio4AnimToolset.
# Installed with the mpPipe shelf by pipeDev/pipelineInstaller (its tools
# use the pipe's own modules, e.g. publishTool_api's pipe group).

SHELF_NAME = "mpModel"

# Reloaded in import order on each click, so a reinstall takes effect
# without restarting Maya (see shelfDev/mpPipe/shelf_config.py).
RELOAD_ORDER = ("publishTool_api", "publishTool_textures", "publishTool_env", "pipeEnv",
                "buildTool_api", "modelTool_convert", "modelTool_usd", "modelTool_usd_ui",
                "modelTool_usdEdit", "modelTool_usdEdit_ui",
                "fbxExport")


# ropeGen uses none of the pipe's modules, so it reloads only its own.
ROPE_RELOAD = ("ropeGen_knots", "ropeGen_core", "ropeGen_api", "ropeGen_ui")
PANEL_RELOAD = ("panelGen_surface", "panelGen_core", "panelGen_api", "panelGen_ui")
# frameGen builds on panelGen and the shared kit (modelDev/modelKit).
FRAME_RELOAD = ("panelGen_surface", "panelGen_core", "panelGen_api", "panelGen_ui",
                "modelKit_beams", "modelKit_scene", "modelKit_ui",
                "frameGen_core", "frameGen_api", "frameGen_ui")
ACCESS_RELOAD = ("panelGen_surface", "panelGen_core", "panelGen_api", "panelGen_ui",
                 "modelKit_beams", "modelKit_plan", "modelKit_scene", "modelKit_ui",
                 "accessGen_core", "accessGen_wear", "accessGen_grow", "accessGen_scaffold", "accessGen_api", "accessGen_ui")
PIPE_RELOAD = ("panelGen_surface", "panelGen_core", "panelGen_api", "panelGen_ui",
               "modelKit_beams", "modelKit_plan", "modelKit_scene", "modelKit_ui",
               "frameGen_core", "frameGen_api",
               "pipeGen_route", "pipeGen_core", "pipeGen_api", "pipeGen_ui")


def _command(module, call, order=RELOAD_ORDER):
    return ("import importlib\n"
            "for _n in %r: importlib.reload(importlib.import_module(_n))\n"
            "import %s\n"
            "%s.%s()" % (order, module, module, call))


BUTTONS = [
    {
        "label": "Convert",
        "tooltip": "Convert to Model: select a published model or environment brought in "
                   "from the pipe and click. It becomes a plain Maya model you can work on "
                   "and republish: imported, no pipe group, no namespace, nothing moved. "
                   "Asset scenes only.",
        "icon": "iconModelConvert.png",
        "command": _command("modelTool_convert", "run"),
    },
    {
        "label": "USD Hierarchy",
        "tooltip": "USD Hierarchy: builds geo_USD (red) > render / proxy for publishing the "
                   "model as USD (Publish puts it in <asset>_model_GRP, the USD's top prim). Moves "
                   "what's picked into render (the meshes that render) or proxy (a light "
                   "stand-in), where it is in the world.",
        "icon": "iconModelUsdHierarchy.png",
        "command": _command("modelTool_usd_ui", "show_hierarchy"),
    },
    {
        "label": "USD Names",
        "tooltip": "USD Names: name what's picked (<asset>_<part>_GEO, groups <part>_GRP) "
                   "and fix names that would clash or break the convention before a USD "
                   "publish: duplicates, namespaces, missing _GEO / _GRP, shape names.",
        "icon": "iconModelUsdNames.png",
        "command": _command("modelTool_usd_ui", "show_names"),
    },
    {
        "label": "USD Edit",
        "tooltip": "USD Edit: select a USD model Build loaded (viewport or Outliner), choose "
                   "this shot or the asset (every shot), click Edit, move it, click Save. "
                   "In the asset's own scene, Apply Asset Edits moves the Maya model to match, "
                   "ready to publish. The published file is never changed.",
        "icon": "iconModelUsdEdit.png",
        "command": _command("modelTool_usdEdit_ui", "show"),
    },
]

# Not a pipe tool (user 2026-11-24): its source is the top-level modelDev\,
# it only reads the scene's path. Shipped in the mpPipe package with the shelf.
BUTTONS.append({
    "label": "FBX",
    "tooltip": "FBX Export: exports the selected geometry and cameras as FBX to this "
               "asset's or shot's Substance Painter folder, in your own folder "
               "(<film>/substancePainter/assets/<type>/<asset>/<login>/fromMaya, or "
               ".../sequences/<seq>/<shot>/<login>/fromMaya), as <name>_v001.fbx, "
               "v002, ... Camera animation is baked over the playback range.",
    "icon": "iconModelFbxExport.png",
    "command": _command("fbxExport", "run"),
})

# Not a pipe tool either (user 2026-12-15: "this tool belongs on the mpModel
# shelf"): its source is modelDev\ropeGen\, and it needs no film project.
BUTTONS.append({
    "label": "Rope",
    "tooltip": "Rope, Cable & Chain: builds ropes (twisted or braided), cables and chains to "
               "a set length and thickness (1 unit = 1 cm), lying straight, coiled, in a "
               "figure-eight, hanging from a hook or along a curve, with a slider from neat "
               "to messy. Adds knots to ropes and joiners to cables and chains. Select one made earlier and click Edit selected to change it.",
    "icon": "iconModelRope.png",
    "command": _command("ropeGen_ui", "show", ROPE_RELOAD),
})

# Same again: its source is modelDev\panelGen\ (user 2026-12-15).
BUTTONS.append({
    "label": "Panels",
    "tooltip": "Panels & Windows: select an object, a NURBS surface or some faces and cover it in "
               "sci-fi plating, riveted steel, container sides, corrugated iron or flat panels, with "
               "bolts, trims and beams, and rows of industrial windows. Works on flat and curved "
               "surfaces (1 unit = 1 cm), with sliders for overlap, randomness, messiness and wear. "
               "Select panels made earlier and click Edit selected to change them.",
    "icon": "iconModelPanels.png",
    "command": _command("panelGen_ui", "show", PANEL_RELOAD),
})

# Source: modelDev/frameGen/ and modelDev/modelKit/ (user 2026-12-15).
BUTTONS.append({
    "label": "Frame",
    "tooltip": "Building Frame: select a low-poly building with its doors and windows and get its "
               "structure: steel I-beams, riveted lattice iron, timber or box steel, with trusses or "
               "rafters, rails, bracing and bolts. Can add rows of windows. Select a frame made "
               "earlier to change it.",
    "icon": "iconModelFrame.png",
    "command": _command("frameGen_ui", "show", FRAME_RELOAD),
})

# Source: modelDev/accessGen/ and modelDev/modelKit/ (user 2026-12-15).
BUTTONS.append({
    "label": "Ladders",
    "tooltip": "Ladders, Stairs and Scaffolding: select an object or some of its walls and add a ladder, "
               "stairs or scaffolding that fits its height. Building site, refinery, industrial "
               "revolution, timber or sci-fi. Select two points to join them. Select one made earlier "
               "to change it.",
    "icon": "iconModelLadders.png",
    "command": _command("accessGen_ui", "show", ACCESS_RELOAD),
})

# Source: modelDev/pipeGen/ and modelDev/modelKit/ (user 2026-12-15).
BUTTONS.append({
    "label": "Pipes",
    "tooltip": "Pipes and Ducts: select a surface or some of its faces and cover it in pipes, electrical "
               "conduit or air conditioning ducts, with bends, supports, valves and vents. Select doors "
               "and windows with it to go round them, or a curve to follow it. Select some made earlier "
               "to change them.",
    "icon": "iconModelPipes.png",
    "command": _command("pipeGen_ui", "show", PIPE_RELOAD),
})
