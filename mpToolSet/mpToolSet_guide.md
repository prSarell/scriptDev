# mpToolSet — Tool Guide

## Installation

1. Drag `install.py` onto the Maya viewport
2. All four shelves (mpModel, mpRig, mpAnim, mpFX) are built automatically
3. To uninstall, drag `uninstall.py` onto the viewport
4. If you need ngSkinTools (see below), separately drag `ngSkinTools2/install.py` onto the viewport — it's not installed by step 1

---

## mpModel Shelf

### Rope (WIP Testing)

Builds ropes, cables and chains. **1 Maya unit = 1 cm**, so a length of 1000 is ten metres.

1. Pick a **Type**, then set the **Length** and **Thickness**. Ropes also let you set the strands, twist and weave
2. Pick a **Pattern**: straight, coiled, figure-eight, hanging from a hook, or along a curve you've selected
3. Click **Create**, then move any slider and the model updates. **Tidiness** goes from neat to messy, and **Try another** gives a different tangle
4. **Knots and joiners** adds knots to a rope, or joiners to a cable or chain. Turn off **Evenly spaced** to choose and place each one
5. Make as many as you like. To change one you made earlier, select it in the scene or choose it in the **Editing** list, and the sliders switch to it

**Tips**
- **UVs:** use Tiling for repeating textures, and Unique for painting or baking
- Fine braids get heavy: use Low detail for anything in the background
- If something looks tangled into itself, click **Try another** or make the coil wider

### Panels (WIP Testing)

Covers any surface in panels: sci-fi plating, riveted steel plates, shipping container sides, corrugated iron or flat panels. It can also cut in rows of windows. **1 Maya unit = 1 cm**.

1. Select an object, a NURBS surface or just some faces, then click **Create**
2. Pick a **Style**, then move any slider and the model updates. For corrugated iron, **Side overlap** and **End overlap** set how far the sheets lap. Sci-fi plating has a **Vents** slider for how many you want, down to none. **Bevel roundness** rounds off the panel edges
3. **Bolts & trims** adds rivets, bolts or screws, corner trims and steel beams
4. **Wear** adds dents, bends and lifted corners, and makes the panels messy or drops some out. The layout stays the same
5. **Windows** adds factory, arched, porthole, sci-fi or sawtooth roof windows. For windows without panels, set **Style** to **No panels (windows only)**
6. To panel something else, select it and click **Create** again
7. To change panels you made earlier, select them in the scene or choose them in the **Editing** list. To move the ones you were just editing on to another surface, select it and click **Move to selection**

**Tips**
- The panels take the place of your original object, so thicker panels don't make it bigger. The original is hidden, never deleted. To build outwards from it instead, change **Original surface** on the Model tab
- **UVs:** nothing overlaps, and everything is at real size (1 UV = 1 metre), so the layout runs outside 0-1. Pack it yourself, or choose the 0-1 option on the Model tab
- If you edit or move the original object, nudge a slider and the panels follow it. Don't delete it while you still want to make changes
- If the panels appear on the inside, tick **Other side of the surface** on the Panels tab
- Small props get a small **Scale** automatically. Raise or lower it to resize everything together
- Panels stop at sharp corners. Change **Corner angle** on the Model tab if they break in the wrong places
- Simple shapes with clean quads work best. Very lumpy sculpted shapes get split into pieces

### Building Frame (WIP Testing)

Builds the structure inside (or outside) a simple low-poly building: steel I-beams, riveted lattice iron, timber, or sci-fi box steel. **1 Maya unit = 1 cm**, and buildings modelled in metres are noticed and scaled.

1. Model the building simply: walls, roof and ideally a floor. Doors and windows should be separate objects
2. Select the building together with its doors and windows, then click **Create**. Your building is hidden, never changed
3. Pick a **Style**, rafters or trusses, and whether the frame is seen from inside, outside or both
4. If it mistook a face, select that face and click **Roof**, **Wall**, **Floor** or **Ignore** (set **The building** to **Show it** on the Model tab first). To add a door later, select it and click **Add as doors or windows**
5. **Parts** turns pieces on and off and sets their spacing. **Windows** adds rows of windows between the posts
6. To change a frame you made earlier, select it in the scene or choose it in the **Editing** list

**Tips**
- Frames shift a little along the building to stay out of doorways
- To clad it, use **Panels** on the same building. **Room for cladding** sets the space left for them
- Sizes follow common building practice so it looks right, but it isn't real engineering
- Works best on gabled, sloping, flat, arched and hipped roofs. Very irregular buildings may need some faces set to **Ignore**

### Ladders, Stairs and Scaffolding (WIP Testing)

Adds ladders, stairs or scaffolding to any object, in building site, oil refinery, industrial revolution, timber or sci-fi style. **1 Maya unit = 1 cm**, and objects modelled in metres are noticed and scaled.

1. Select an object, or only the walls you want it on, then click **Create**. Your object is never changed
2. Choose **Ladder**, **Stairs** or **Scaffolding**, and a **Style**. It fits the height of what's behind it
3. **Position** slides a ladder or stairs around the object. **Create** again adds another one
4. To join two places, select two points (one higher than the other) and click **Create**
5. The **Ladder**, **Stairs** or **Scaffolding** tab has the rest: safety cages, spiral and switchback stairs, rails, netting, how many levels
6. To change one you made earlier, select it in the scene or choose it in the **Editing** list

**Tips**
- Scaffolding follows the outline and height of the object, with square corners and its own way up
- **Wear and tear** (Main tab) makes ladders, stairs and scaffolding lean, settle and sag, with knocked rails and posts. Slide it to **New** for perfectly straight. Every style but sci-fi starts with some. Change **Seed** for different damage
- **Grown over time** adds years of extras to scaffolding: platforms at odd heights, caged ladders, pipes, braces, lamps and hoists, with some parts built higher and some never finished. Oil refinery starts with it on. Slide it to **As built** for tidy scaffolding, or use it with any other style
- Change **Seed** for a different history. Untick **Pipes running through it** to leave the pipes out
- Sizes follow common practice so it looks right, but it isn't real engineering
- It only keeps clear of the object you selected, not others nearby. Use **Position**, or pick fewer walls, to avoid them

### Pipes and Ducts (WIP Testing)

Runs pipes or air conditioning ducts over any surface: refinery pipes, cast iron, copper plumbing, electrical conduit, square or round ducts, and sci-fi. **1 Maya unit = 1 cm**, and objects modelled in metres are noticed and scaled.

1. Select an object, or only the faces you want covered, then click **Create**. Your object is never changed
2. Select its doors and windows (separate objects) at the same time and the pipes go round them
3. Pick a **Style**. **Where** chooses walls, roofs and floors, or ceilings. **Runs** and **Side by side** set how many
4. To decide the route yourself, draw a curve near the surface and select both, or select the curve later and click **Add selected curve, or objects to go round**
5. **Size** sets the thickness, spacing and bends. **Parts** has joints, clamps, valves, vents and branches. For ducts, **Start at an air con unit** adds the unit on the roof
6. To change some you made earlier, select them in the scene or choose them in the **Editing** list

**Tips**
- Don't like the layout? Change **Seed**
- Pipes carry on round the corners of a building, but not from a wall onto a roof
- If it says some runs had no room, use a smaller **Size**, fewer **Runs**, or less **Keep from edges**
- Two sets made separately don't know about each other, so check where they cross

---

## mpRig Shelf

### Ribbon Spine (WIP Testing)

Builds an IK spline ribbon spine rig from a hand-drawn CV curve.

- Draw a CV curve along the spine path
- Select the curve and open the tool
- Set a prefix name (e.g. `spine`, `tail`, `neck`)
- Click Build
- The tool creates FK joints at each CV, an IK spline solver, a NURBS ribbon surface, and follicle-driven skeleton joints
- **Conform Controls:** with more than one spine rig, reshape and recolour rig A's controls, select rig A's `NoTransform000_GRP`, shift-select rig B's, and click Conform Controls. Rig B's controls take rig A's shape and colour but stay in place on rig B

### Edge Curve (WIP Testing)

Builds a curve from polygon edges, ready for the Ribbon Spine.

- Select a run of connected edges on a mesh (e.g. an edge path down a character's back) and click Edge Curve
- One CV is snapped to each vertex along the edges; an open run starts at its lowest point so a spine runs bottom to top
- A closed edge loop makes a closed curve

### Follicle Rig (WIP Testing)

Scatters follicle-driven joints across NURBS or polygon surfaces for surface-riding controls.

- **NURBS Grid tab:** select a NURBS surface, set U/V count, click Create Follicles
- **Poly Vertices tab:** select vertices on a polygon mesh, click Create Follicles
- Select created follicles or their joints, click Add Controllers to generate control curves
- Joints automatically track the surface as it deforms

### MH Blendshape Baker (WIP Testing)

Bakes a Metahuman RigLogic face rig into a portable blendshape rig that works without Epic's plugins.

- Open a scene with the Metahuman face rig loaded
- Set the namespace (`:` for root)
- Auto-detect or manually set the face mesh and teeth mesh
- **Phase 1 — Single Shapes:** poses each control channel to its extreme, captures blendshape targets, and wires weights back via SDK. Set in-between count if needed
- **Phase 2 — Corrective Shapes:** searches control-pair combinations for residual deformation errors, bakes corrective targets. Set a vertex threshold. Can run overnight

### MH Rig Recycle (WIP Testing)

Strips the Metahuman plugin dependency from a baked face rig so it opens cleanly in vanilla Maya.

- Open the scene with the baked blendshape rig
- Set namespace and face mesh (auto-detected)
- Preview Comparison — templates the original RL mesh to wireframe so both rigs respond to the faceboard side by side
- Delete Original Face Meshes — removes all RigLogic-driven meshes once the comparison looks good
- Remove RigLogic Nodes — deletes embeddedNodeRL4 and dnaFileNode plugin nodes
- Delete Face Joints — removes FACIAL_ joints (keeps eyes, head, neck, body)
- Export Standalone Scene — saves a clean .ma with no plugin dependencies
- Delete Bake Targets — removes editable target meshes (irreversible, only after final QA)

### MH DNA Repair (WIP Testing)

Fixes a broken Metahuman DNA file path when the face rig stops evaluating after file relocation.

- Open the tool — it auto-detects the embeddedNodeRL4 or dnaFileNode
- The current DNA path is displayed
- Click Browse to locate the correct `.dna` file on disk
- Click Apply to update the path and restore the rig

### MH Body Clean (WIP Testing)

Cleans up a Metahuman body scene by removing Unreal-specific elements and assigning base colour textures.

- Open a scene with the Metahuman body
- **LODs section:** check which LODs to keep (LOD 0 by default), click Delete Unchecked LODs
- **Lights section:** click Delete Unreal Lights to remove imported Unreal light rigs
- **Textures section:** browse to a maps folder, click Scan to auto-detect head/eyes/teeth/body textures, click Apply Textures to assign them

### VP Shader (WIP Testing)

Assigns colour-coded viewport shaders to Virtual Pancakes selection sets so joint boundary edge loops are visible before sculpting.

- Open the tool — it auto-detects VP selection sets in the scene
- Review the colour key (orange = joint boundary, tan = VP region, blue = structural, grey = secondary)
- Click Apply Shaders
- Click Remove VP Shaders to revert to the original material assignments

### Double Skin Face Rig (WIP Testing)

Adds a second layer of fine surface-joint control to an existing face rig mid-production using a follicle-based two-mesh system.

- **Prep Rig:** select the face mesh, click Prep My Rig — duplicates the mesh, wraps it to the original, creates the two-mesh architecture
- **Follicles:** select faces, edges, or vertices where you want fine control, click Add Selected — each component becomes a follicle-driven joint tracking the surface
- **Build:** click Build Rig — creates the second skin cluster on the duplicate mesh. New joints start at zero weight for painting in without affecting existing weights

### Namespace Stripper (WIP Testing)

Strips namespaces, adds prefix/suffix, and supports reverting names on selected transforms and joints.

- Select objects (optionally with hierarchy)
- Click Strip Namespaces to remove all namespace prefixes
- Use Add Prefix/Suffix to batch-rename
- Click Revert to restore original names (stored on each node)

### ngSkinTools

Layer-based skin weight painting and editing. Installed separately — drag `ngSkinTools2/install.py` (in the mpToolSet download, alongside the main `install.py`) onto the viewport, then restart Maya. To remove it, drag `ngSkinTools2/uninstall.py`.

### Corrective Blendshape Tool (WIP Development)

Adds corrective blendshape targets that activate at specific poses to fix deformation errors.

- **Mesh:** select the skinned mesh and load it
- **Driver Mode:** Auto detects active blendshapes or joint rotations driving the current pose. Switch to Custom to wire the corrective to a specific attribute
- Pose the rig to the problem position
- Click Add Shape — the tool duplicates the mesh for sculpting
- Sculpt the correction on the duplicate
- Click Apply — the tool computes the per-vertex skin-matrix inversion, creates the blendshape target, and wires it to the detected driver

---

## mpAnim Shelf

### multiTool (WIP Testing)

Dockable animation utilities panel that lives in the Channel Box tab area. Contains collapsible sections:

- **Snap:** select objects (driver last), click Snap. Shift+click for translate/rotate/scale options
- **Constraints:** one-click point, orient, or parent constraints. Select driven then driver last. Ctrl+click for no offset
- **Aim Rig:** builds a temporary aim rig for overlap/follow-through animation. No selection = origin, one object = snap to it, multiple = chained aim. Bake & Flip or Bake Aim when done
- **Physics:** Gravity Ball creates a bouncing ball sim from selection. Ballistics bakes a projectile arc (shift+click for presets, optional floor plane)
- **Ref Plane:** pins a reference image plane to the top-right of the active camera. Right-click to remove. Sync Frame Offset matches image sequence timing
- **Cycle Keys:** tiles selected keyframes forward, backward, or both by N reps
- **Bake:** Bake to World (one object), Bake to Object (driven then driver), Bake to Origin Space (removes constraints, optional anim layer target)
- **Learn Me Something:** random animation tip
- **Panic:** take a breath

### Playblast Manager (WIP Testing)

Creates versioned JPEG playblast sequences with frame burn-ins.

- Open the tool — output path is auto-derived from the current Maya project
- Review the output location (mirrors `scenes/` folder structure into `images/`)
- Click Playblast — creates a versioned subfolder (`v001`, `v002`, etc.)
- Burn-ins are stamped onto JPEGs: frame rate (top-left), scene name (top-centre), frame number (top-right)
- After playblast, opens the sequence in the system viewer
- Optional keep/delete workflow for reviewing takes

### Shot Submit (shotSub)

Playblasts your shot and publishes it to ShotGrid for review.

- **If shotSub says RV isn't signed in:** open RV, sign in to ShotGrid with your RMIT login when it asks, close RV, then try again. RV makes the review movie, and it can't do that while it's signed out — ShotGrid would only get a thumbnail.

### Camera Preset Manager (WIP Testing)

Saves and applies named camera and viewport presets to JSON files on disk.

- Enter or load a camera name from selection
- Type a preset name (e.g. `previs_001`, `blocking_001`)
- Click Save Preset — stores camera transform, viewport mask flags, and render settings
- Select a preset from the dropdown and click Apply to restore it
- Delete or Refresh presets as needed

### Cloth Chain Sim (WIP Testing)

Builds and controls nCloth chain rigs for secondary animation (tails, ropes, dangling objects).

- Select the joint chain or curve to rig
- Build the cloth chain rig
- Adjust nCloth material presets (silk, leather, rubber, chain mail, etc.)
- Keyframe per-segment dynamic constraint strength for partial pinning
- Use the aim chain mode for twist-stable secondary motion
- Adjust nucleus settings (gravity, wind) in the tool

### Studio Library (3rd Party)

Animation pose and clip library manager. Ships bundled with mpToolSet.

### JiffyPomo (WIP Testing)

Pomodoro timer and task tracker that runs inside Maya.

- Set a focus duration and break duration
- Start the timer and work on your shot
- Use the Prompts tab for reflection questions between sessions
- Use the Notepad tab for quick notes
- View session history in the Summary tab
- Configure preferences in Settings

### JiffySchedule (WIP Testing)

Production schedule and shot tracker for managing animation assignments inside Maya.

- Add shots to the shot list with status, assignee, and deadline
- Track progress per shot
- View the schedule overview

### shortCuts (WIP Testing)

Hotkey preset manager for switching between workflow-specific hotkey sets.

- View current hotkey assignments
- Switch between named presets (e.g. animation, rigging, modelling)
- Customise bindings per preset

### Playback Tempo Tool (WIP Testing)

Keyframes variable playback speed across a shot and bakes the result into rig animation.

- A locator is created with a custom playback speed attribute
- Keyframe the speed attribute across the timeline (e.g. slow for impacts, fast for anticipation)
- Assign rigs to the tempo tool so it knows which controllers to retime
- Click Bake — the tool resamples all assigned rig animation at the variable speed and writes new keys

### MH Facial Transfer (WIP Testing)

Transfers FBX facial animation exported from Unreal back onto the Metahuman face control board in Maya.

- In Unreal: bake the face animation sequence, export as FBX (compatibility 2020, morph targets on, preview mesh on)
- In Maya: open or reference the Metahuman scene with the face control board
- Select anything on the Metahuman and click Set Current Metahuman
- Click Import FBX and browse to the exported animation file
- The tool maps the FBX morph target curves onto the matching face board controls
- Export Facial FBX to save the result for re-import into Unreal's level sequence

---

## mpFX Shelf

### BOSS Ocean (WIP Testing)

Builds a Bifrost spectral-wave ocean on a mesh (needs the Bifrost plug-in, which loads automatically).

- Create a poly plane at the size you want the ocean
- Select it and click BOSS Ocean — the waves are sized to the plane
- Play the timeline to see the waves move

### Freeze Ocean (WIP Testing)

Copies a BOSS Ocean at the current frame into a plain, static mesh — handy for wavy ground or terrain.

- Go to the frame whose wave shape you like
- Select the BOSS Ocean and click Freeze Ocean
- A new mesh named after the frame is created; the ocean is left untouched

### Cloud (WIP Testing)

Turns a mesh into an Arnold volume cloud.

- Create a sphere and scale/flatten it — it's the container the clouds live in
- Scale it **before** clicking Cloud: density and step size are worked out from the container's size when the tool runs, so the cloud looks the same at any scene scale (including real-world cm scale). If you resize the container afterwards, delete the cloud setup and click Cloud again
- Select it and click Cloud — the cloud placement node is selected afterwards
- Scale the placement node to change puff size; lower Density on the cloudVolume shader for wispier clouds
- Volumes are slow to render — test with a small render region

### Snow Land (WIP Testing)

Slope-based landscape shader: snow on flat areas, rock on steep slopes.

- Select a landscape mesh (or a BOSS Ocean / frozen ocean mesh)
- Click Snow Land — an aiStandardSurface with a Maya Snow texture is assigned
- Render with Arnold to see the result
