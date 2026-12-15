# Houdini pipe: brief for Chris (2026-12-14)

**Goal:** Chris (Jones) builds the Houdini side of the RMIT film pipe,
replicating the pipe we've built in Maya. Students will move between Maya
and Houdini on the same film, on the same H, signed in as the same person,
and see the same folders, names, rules and ShotGrid records in both.

**Who this is for:** Chris, and the Claude sessions he builds with. Give
Claude this file, `pipeDev/CLAUDE.md` (the core principles),
`pipeDev/PIPE_RULES.md` (the detailed rules) and how you build tools in
Houdini. Ask it to follow this brief and to **ask the project lead
(Patrick) before changing anything marked LOCKED or DECIDED**. The why
behind every decision is in `pipeDev/filmPipeline_spec.md`; Build's own
brief, written to carry to other programs, is `pipeDev/build_brief.md`.

**Status of this brief:** the rules below are DECIDED for the whole pipe.
Anything Houdini-specific is marked **SUGGESTION** (for Chris to confirm
or replace with how Houdini works best) or **OPEN** (decide with the
project lead).

**Timing:** students start in March 2027. NWF (*Not Worth Fixing*) is the
test film, with real people sharing and contributing. Aim to have
Houdini publishing to and building from the same H as Maya well before
then.

---

## 1. The pipe in one page

**Two drives.**

| Drive | What it is | What goes there |
|---|---|---|
| **H** | Shared storage: a USB stand-in (the T7), a server (UNC path), or online (Google Drive now, RMIT's storage later). The source of truth. | **Only publishes.** Nothing is saved to H except by Publish. Nothing on H is ever edited or deleted. |
| **Scratch** | Each person's own local drive, small. | Their working files, plus copies of only the publishes their scenes use. |

- Scratch has the **same folder layout as H**, 1:1.
- Drive letters are never hard-coded. H and scratch are settings, and
  paths inside scene files go through the environment variable
  **`$PIPE_SCRATCH`** (the scratch root), so a scene opens from any
  drive.
- **No work happens on H**, including the pipe's own processing. A
  publish is built on scratch, then the finished files are sent to H.

**One way in, one way out.**
- **Build** is the only way published work comes into a scene, copied
  from H to scratch.
- **Publish** is the only way work goes out to H.

**Folders** (H and scratch the same; the same layout in every program's
folder):

```
<film>\<app>\assets\<type>\<asset>\...
<film>\<app>\sequences\<SEQ>\<SHOT>\...
```

- `<film>` is `<NAME>_<TYPE>`, e.g. `NWF_SHF`.
- `<app>` is the program's folder: `maya`, `houdini`, `substancePainter`,
  `gaffer` and so on.
- Asset types: `character`, `environment`, `prop`, `vehicle`.
- Shot and sequence folders use the ShotGrid codes as they are
  (`SEQ010_120`). Asset folders are camelCase versions of the ShotGrid
  names (`Scout's House` -> `scoutsHouse`).
- Inside an asset or shot, every person works and publishes in their own
  folder: `scenes\<department>\<login>\`.
  - Example: `NWF_SHF\maya\sequences\SEQ010\SEQ010_120\scenes\anim\e131988\`.
  - Only Maya makes Maya projects. What goes inside a Houdini shot folder
    follows Houdini's own needs (**OPEN**, see section 4), but the
    `<department>\<login>` rule holds.

**Departments** (LOCKED, in this order): Modeling, Rigging, Creature,
LookDev, Layout, Animation, FX, Lighting.
- Folder codes: `model`, `rig`, `creature`, `lookDev`, `layout`, `anim`,
  `fx`, `lighting`.
- There's no Environment department: environments are modelled.

**Who you are.**
- The **login** is the person's RMIT ID (`e131988` for staff, `s1234567`
  for students). Every folder and published name uses it.
- People sign in to ShotGrid **once, in pipingHot** (the staff and
  student desktop app). Every tool uses that sign-in, and the login only
  ever comes from it, never from the computer's user name.
- **No tool works unless you're signed in.**

**Published names** are set by Publish: `<asset or shot>_<login>_<code>_v###`,
e.g. `SEQ010_120_e131988_fx_v003`.
- Published files are read-only and never change. A fix is a new version.
- Version numbers count up in the person's own folder.
- "Latest" means the newest by time, across everyone.

**ShotGrid** defines things (people, asset and shot names, Tasks); the
folders decide where files go.
- Every publish makes a ShotGrid **Version** on the asset's or shot's
  department Task, with a movie.
- The shot Tasks are: Layout, Final (Animation), VFX (FX) and Lighting.

---

## 2. The principles (read `pipeDev/CLAUDE.md` in full)

1. **Linear plumbing, non-linear filmmaking.** Data has a direction, but
   every stage stays live. Newer work is offered, never forced. "The goal
   is not perfection, the goal is authenticity."
2. **Artists are trusted.** Every published file type is available to
   every department. Publish checks what would break the pipe for
   others, not the quality of the work.
3. **H holds the film, scratch holds your work.**
   - No work on H.
   - **Sending to H never holds the artist up.** Uploads run in a
     background process, never in the program's main thread.
   - "Done" means on H for everyone.
   - Never use a sync client (OneDrive, Dropbox or Drive desktop) as H.
4. **Nobody overwrites anyone else's work.** Own folders, new numbered
   files, nothing edited or deleted on H.
5. **The same structure everywhere.** Every program's folder has
   `assets\` and `sequences\`. Hand-offs between programs go to
   `<app>\<asset|shot>\<login>\from<SourceApp>\<name>_v###`.
6. **Off-pipe: refuse, with a fix.** When a student goes off-pipe, tools
   refuse rather than warn, and offer a button that fixes it. Files a
   scene uses from off-pipe (textures, for example) are copied into the
   publish, not refused.
7. **Frame ranges come from the edit, in the shot's own frames.** Never
   assume a shot starts at 1001. The edit (a ShotGrid Cut, published
   from pipingHot) says which of the shot's frames are used, and only
   those are cached and rendered by default. The artist can always
   override.

---

## 3. What Houdini does in the film

- **DECIDED (2026-12-02): FX only publishes caches.** In the first
  end-to-end run (anim -> FX dress sim -> caches -> Lighting -> render),
  FX's job was to take the animation in, simulate, and hand caches to
  Lighting. Houdini is FX's program.
- **In:** what Maya already publishes for other programs.
  - Animation and Layout **caches** (ABC and USD) in the shot:
    `<shot>\cache\{alembic,usd}\<department>\<login>\<shot>_<login>_<code>_v###.<ext>`.
  - The shot **camera** as ABC, USD or FBX, baked and world-space, beside
    the caches (`..._cam_v###.<ext>`), with a `.json` of its frames, fps,
    units and film back.
  - **Models** as USD (`.usd` / `.usdz`) and ABC from Modeling publishes.
- **Out:** FX caches in the shot, published under `fx\<login>\`, which
  Maya's Build loads for Lighting. **OPEN:** the formats (ABC, USD, VDB
  for volumes?) and the folder.
- **Frames:** the shot's cut range is on ShotGrid. Read the Shot's
  `sg_cut_in` / `sg_cut_out`, which hold the shot's own frames (spec §4q).
  Caches cover those frames by default, plus handles if FX needs them
  (**OPEN**).
- **Scale:** Maya works in cm and Houdini in m. The camera `.json` records
  the units. Keep any scale fix as a setting, not hard-coded (spec, "Houdini
  preset" still OPEN).

---

## 4. The tools, rule by rule

For each tool: the rule (applies everywhere), what Maya does today, and a
suggestion for Houdini.

### Build (the only way in)
- **Rule:** lists what's published on H for the film, and copies only the
  versions the scene uses onto scratch, at the same path. It never reads
  live off H. The shot comes from where the scene is saved. Any
  department can bring in anything.
- **Maya today:** `buildDev/buildTool_api.py`, `buildTool_ui.py`. Add to
  list: Department / Asset or Shot / Type / Item, then +, then Build.
  References point at the scratch copies through `$PIPE_SCRATCH`.
- **Houdini, SUGGESTION:** a shelf tool or Python panel that brings caches
  and cameras into `/obj` (File / Alembic SOPs) or into Solaris
  (Sublayer / Reference LOPs). Paths written as `$PIPE_SCRATCH/...`, with
  `PIPE_SCRATCH` set when Houdini starts (e.g. in `houdini.env` or a
  `456.py` / `pythonrc.py`, from where the `.hip` is saved, as Gaffer does
  in `lightingDev/gafferPipeStartup.py`).

### Publish (the only way out)
- **Rule:**
  - The scene must be saved in the right place
    (`...\scenes\<department>\<login>\`), or Publish refuses with a fix
    (Save Here).
  - It builds the whole publish on scratch, in a staging folder laid out
    like H.
  - It names the output, then sends the finished files to H in the
    background: add and lock, scene last.
  - If anything is already there, it refuses and copies nothing. If the
    copy breaks halfway, what it copied is taken back.
  - The ShotGrid Version is made only once the files are on H. The
    window says "on its way", never "published", until then.
- **Maya today:** `publishDev/publishTool_api.py` (naming, folders,
  `Staged`, ShotGrid Version), `publishTool_handoff.py` (the background
  send), `publishTool_anim.py` (caches, playblast movie).
- **Houdini, SUGGESTION:** a Publish shelf tool that writes the caches
  (ROPs: Alembic, USD, Geometry/VDB) into the staging folder over the
  cut range, makes a flipbook movie, then hands the folder to the same
  background send. The send and the H code are plain Python (see
  section 5), so Houdini should reuse them, not rewrite them.

### Review movies (shotSub)
- **Rule:** an artist sends a movie of their work to ShotGrid for review
  at any time, on the shot's department Task, as Version
  `<shot>_<login>_<dept>_sub_v###`, with `sg_first_frame` /
  `sg_last_frame` filled in (RV plays cuts by them). Pipe-only. The
  upload runs in the background.
- **Maya today:** `shelfDev/mpAnim/tools/shotSub.py`.
- **Houdini, SUGGESTION:** flipbook to a movie, then the same Version
  fields and the same background upload.

### Renders (renderSub) and Scout
- **Rule:** any department can fire its own test render. The default
  frames are the edit's. The movie goes to ShotGrid, and the frames go
  to H in the background.
- **Maya today:** `lightingDev/renderSub_api.py`. **Scout**
  (`scoutDev/`) is the standalone app that runs the render queue and
  shows every upload, with Pause, Kill and Restart.
- **Houdini, OPEN:** whether Houdini renders (Karma) go through Scout
  too. Gaffer's renders are meant to (spec §4j).

### pipingHot (already shared)
- The desktop app for staff (and soon students). It handles sign-in,
  projects, people, shots and assets on ShotGrid, the folders on H, and
  the edit (EDL -> ShotGrid Cut, with the cut's movie).
- It lays down the film's folders for **every** program, `houdini\`
  included. Houdini needs nothing new there unless the shot folder
  needs more than `assets\` / `sequences\` (**OPEN**).
- See `pipeDev/desktopDev/DESKTOP_TOOL.md`.

---

## 5. Code Houdini can share (plain Python, no Maya)

These run outside Maya and should be reused, not copied and changed:

| Module | What it does |
|---|---|
| `storageDev/hfs.py` | Every read and write on H, whatever H is (drive, server, Google Drive via `gdrive.py`). Add-only, checksum-confirmed. |
| `desktopDev/sg_signin.py` | The shared ShotGrid sign-in made in pipingHot: who you are, which site. |
| `desktopDev/sg_edit.py`, `sg_movies.py` | The edit on ShotGrid: shot frame ranges, cut movies. |
| `scoutDev/scout_worker.py`, `publishDev/publishTool_handoff.py` | The background send to H and ShotGrid (check them for any Maya imports before reusing). |
| `<film>\pipeline.json` on H | Film settings: film code, ShotGrid project id, departments. |

`publishTool_api.py` imports `maya.cmds`, so its naming and folder
functions (`personal_folder`, version numbering, `DEPARTMENTS`) can't be
imported from Houdini as they are. **SUGGESTION:** move the shared,
program-free parts into one small module both programs import, so names
and folders can never drift apart. Agree this with the project lead
first, because it touches the Maya pipe.

---

## 6. OPEN: to decide with the project lead

1. Where Houdini's code lives. **SUGGESTION:** `pipeDev/houdiniDev/` in
   this repo, on its own branch, so the shared modules stay one copy.
2. What goes inside a Houdini shot or asset folder (`.hip` files in
   `scenes\fx\<login>\`? `cache\`? `render\`?).
3. FX cache formats and folders, and how Maya's Build lists them (Type
   Cache, Item...). Build's dropdowns are LOCKED: changes there are the
   project lead's call.
4. Handles on FX caches beyond the cut range.
5. The Houdini scale preset (cm <-> m) for Maya's exports.
6. Whether Houdini renders go through Scout.
7. How Houdini is installed for students, alongside the pipe's one
   download that asks "Where is your H?".

---

## 7. Working rules

- Never push to `main`. Work on a branch (e.g. `houdini/<name>`) and open
  a pull request; the project lead reviews and merges.
- Don't touch `mpToolSet/` or `studio4AnimToolset/`: those publish to
  students.
- Never commit credentials (ShotGrid keys, Google client secrets).
- Record every Houdini decision in the spec (`filmPipeline_spec.md`)
  marked DECIDED, OPEN or SUGGESTION. Add any principle the project lead
  states to `pipeDev/CLAUDE.md` in the same commit.
- Test with H on the T7 first, then Google Drive, so the "works on any H"
  rule is proven both ways.
