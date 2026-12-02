# pipingHot (the desktop tool): requirements for its future build

**Name: pipingHot** (DECIDED 2026-12-02). Its icon is the pipe's Outliner
logo for now (`icons/pipingHot.png` + `.ico`, made by
`icons/gen_iconPipingHot.py`).

The desktop tool is the staff tool that sets up and keeps up a film outside
Maya: plain Python, Windows and Mac. Today its job is done by
`desktopDev/h_sync.py` (folders on H from ShotGrid, add only). This page
collects what the full tool has to do, as the project lead decides it, so
the build starts from one list. Details stay in `filmPipeline_spec.md`
(section numbers below).

## People: who everyone is (DECIDED 2026-12-01)

The project lead: "I don't want shot sub to define how I get to shotgrid
like it use to. It wasn't a great work flow for the students ... this will
be something the desktop tool would handle going forward."

- **Everyone's pipe login is their RMIT ID:** `s1234567` for students,
  `e131988` for staff. It names every publish and folder
  (`scenes\<dept>\<login>\`), and it's how ShotGrid knows who you are.
- **ShotGrid stores it on the person:** People page, field **RMIT ID**
  (`HumanUser.sg_rmit_id`, text; made 2026-11-30 on the dsc site). The
  tools sign in to ShotGrid as the person whose RMIT ID is the pipe's
  login (`shotgridConnect.current_login`). No tool asks a student for a
  number or an email.
- **Students:** their ID is also in their ShotGrid login
  (`s1234567@student.rmit.edu.au`), so the tools fall back to that when
  RMIT ID is empty. **Staff:** it's not in their email, so **RMIT ID must
  be filled in** or ShotGrid won't know them (2026-12-01: only Patrick's
  is set, 1 of 7 active people).
- **The desktop tool must:**
  1. Fill in **RMIT ID** for every person on the film's ShotGrid project
     when it sets up or syncs the film: students from their login
     (`s<digits>`), staff typed in once by whoever runs it (or a class
     list).
  2. Report anyone it can't fill in, and anyone whose RMIT ID clashes
     with someone else's.
  3. Never create ShotGrid people itself: adding a person sends an invite
     and uses a seat (staff approve that).
  4. Tell each machine who its user is if the OS user name isn't their
     RMIT ID (the pipe's `pipeline_config.json`, `publish_as`), e.g.
     staff or home machines. On RMIT lab machines the Windows user name
     is the student number, so nothing is needed.

## Already decided for it (see the spec)

- **Same folder structure in every software folder** (spec §3f, rule
  2026-11-30): `assets\<type>\<asset>\` and `sequences\<SEQ>\<SHOT>\` in
  maya, houdini, substancePainter and the rest; only `maya\` makes Maya
  projects. Built in `h_sync.py` (`film_skeleton`, `APPS`).
- **Per-artist Substance Painter folders** inside each asset (spec §3i).
- **The Studio Library show library** (`show\`, `sequences\`, a face and
  body folder per character in every shot; spec §4b). Built in
  `h_sync.py`.
- **New assets and shots from ShotGrid** (decided 2026-10-19: staff make
  folders from ShotGrid, Publish doesn't). Built in `h_sync.py`; it skips
  everything under `scenes\`.
- **Editing hand-off** (suggestion, spec §4j area): publish an EDL plus
  the editor's project file to `premiere\cuts\<login>\`.
- **EDLs are the desktop tool's job (DECIDED 2026-12-02).** The project
  lead: "EDLs will be handled by the desktop tool." The Maya tools don't
  get an EDL / edit step.

## Who uses it, and its window (DECIDED 2026-12-02)

The project lead: "It's going to need a UI for a few things."

- **For teachers (staff) only.** "There will be a student app that is
  similar, but that will come later." Keep the code that doesn't depend
  on the window shareable with that student app.
- **Teachers may not have Maya.** So it's a standalone
  app for Windows and macOS with its own Python, not something run
  through mayapy. Nothing in its code may import Maya.
- **It has a window.** The first version covers:
  1. **Set up / sync a film's folders** on H (what `h_sync.py` does
     today, plus starting a new film from nothing).
  2. **People and RMIT IDs** (the section above).
  3. **Class list and roster**: import a class-list CSV, add and remove
     students on the ShotGrid project, assign Tasks.
  4. **Create shots, assets and Tasks** in ShotGrid (batch; includes
     what `asset_tasks.py` does).
  5. **Upload EDL files** (the editing hand-off below).
  6. **Assign staff and students to ShotGrid projects** (2026-12-02: "it
     needs to be able to assign staff and students to projects on
     shotgrid too"). Adds and removes people on a Project's People list
     (`Project.users`, a multi-entity field; NWF has 17). Only people
     who already exist on the site: creating a ShotGrid person still
     needs staff approval (People rule 3 above). A person's permission
     group (Admin / Manager / Artist) is site-wide, not per project, so
     assigning someone to a project never changes it.

## Signing in to ShotGrid (DECIDED 2026-12-02)

- **The shared script key for now**, found like h_sync's
  (`find_config`), never shown. The project lead: "go with the shared
  key for now".
- **Before it goes to every teacher:** each teacher signs in through
  Autodesk's own page in their browser (the site uses Autodesk
  sign-in, `user_authentication_method: oxygen`, with the app session
  launcher on). The tool never asks for a password or a staff number;
  their RMIT ID comes from their ShotGrid person (asked once if blank).
  Typing an Autodesk password into the tool was considered and dropped:
  ShotGrid refuses it from scripts on Autodesk sign-in sites.

## Built so far (2026-12-02, `pipe/desktop-tool-ui`)

- `desktop_app.py`: the window (PySide6). **Film folders** tab: choose
  H (remembered), pick a film or **New film...** (film code and type,
  and its ShotGrid project: makes `<FILM>_<TYPE>\pipeline.json`),
  **One ShotGrid project per film** (2026-12-02: NUL_SHF landed on NWF's
  project because New film could only pick an existing one): New film
  offers "New ShotGrid project" (makes it, named by staff; projects use
  no seats; first live try will show whether the script key may create
  projects), marks projects another film uses and refuses them, and
  relinks a film already sharing another film's project (only the link
  in pipeline.json changes, its design stays).
  **A film only ever shows its own data** (user 2026-12-02: "It's
  confusing seeing data connected to another film when you are trying to
  create something new. I immediatly assumed it was just going to
  replicate everything the same as NWF"). If films share a project, the
  built one(s) own it; one with nothing on H but its pipeline.json is
  borrowing: every tab, the design panel and Check refuse it, with how
  to give it its own project (`h_sync.own_project_id`).
  **Check against ShotGrid** (h_sync's dry run), **Build** (asks
  first). ShotGrid and disk work run off the window's thread.
- **People, Shots & assets, Edit tabs** (built 2026-12-02, user: "move on
  adding the functionality for People Shots & Assets and Edit").
  `desktop_tabs.py` is the window; the work is in `sg_people.py`,
  `sg_shots.py`, `sg_edit.py` (no Qt, for the student app later); tested
  by `test_desktop_tabs.py` (fake ShotGrid). Each tab works on the film
  picked in Film folders, loads when first opened, and asks before any
  write.
  - **People:** everyone active on the site, ticked if on the film. Tick /
    untick to add / take off (Project.users add/remove, permission groups
    untouched); **Add person...** finds one person on the site by RMIT ID,
    login, email or part of a name and ticks them (picks if several match;
    no match = add them on the ShotGrid site first, never created here);
    **Remove** unticks the selected people (user 2026-12-02); both apply
    on Save like the ticks. Type staff RMIT IDs; **Fill in RMIT IDs** fills students'
    from their logins; **Class list CSV** ticks the listed students on
    ShotGrid, lists who isn't on ShotGrid yet (never created here), offers
    to untick students not on the list. Save refuses clashing or malformed
    IDs. **This computer's RMIT ID** saves `shotgrid_as` in the pipe's
    settings (People rule 4).
  - **Shots & assets:** new shots (sequence made if new, codes
    `<SEQ>_<NNN>` from first / how many / every) each with the six Tasks
    every NWF shot has (Layout, Blocking, Final, VFX, Lighting,
    Compositing, under their Shot Steps); new assets by type with
    `asset_tasks.py`'s Tasks; **Make missing Tasks** for what ShotGrid
    already has (the FULL_CUT reference shot gets none); **Assign /
    Unassign** selected Tasks to someone on the film. Only adds.
  - **Edit:** EDL (CMX 3600) + optional `.prproj` / `.drp`. Read matches
    clips to shots by clip name (else reel), picture only, non-shots
    (music, titles, black) left out. Publish copies to
    `<film>\premiere\cuts\<login>\<FILM>_<login>_edit_v###.edl` (+ project;
    `davinciResolve\` for a `.drp`), read-only, never replacing; then one
    ShotGrid Cut per sequence (code = the file name, + `_<SEQ>` when the
    edit spans several; revision = version; EDL attached) with a CutItem
    per shot, and (ticked by default) the shots' `sg_cut_in/out/duration/
    order`. Source frames as the EDL gives them (shot movies start at 0,
    like NWF's cut fields); edit in/out from 1. The login is this
    computer's RMIT ID (editable).
  - Smoke-tested read-only on NWF 2026-12-02. **Nothing has been written
    to ShotGrid by the tabs yet:** first real Save / Create / Publish is
    the hand test. NWF has 73 asset Tasks missing by `asset_tasks.py`'s
    rules (never applied there); Make missing Tasks would add them.
- `h_sync.py`: a new film needs no existing project on H. It uses the
  built-in Maya project (`mayaProjectTemplate\workspace.mel` +
  `TEMPLATE_FOLDERS`, Maya's own default project), then copies the
  film's own layout once one exists. `new_film`, `film_folder_name`,
  `shotgrid_projects`.
- `pipingHot_mac.command` / `pipingHot_windows.bat`: double-click.
  The first run makes `.venv` and installs `requirements_desktop.txt`.
  Every run puts a pipingHot icon on the desktop (Windows: a shortcut
  with `pipingHot.ico`; macOS: a small `pipingHot.app` with the icon), so
  teachers open it from there afterwards. The macOS one isn't tested yet.
  For teachers **without** Maya (needs Python from python.org).
- **The pipe install puts it on the desktop** (user, 2026-12-02: "add it
  the install functionality for the pipe"). `pipelineInstaller/install.py`
  copies `build_zip.DESKTOP_FILES` to `Documents\maya\pipingHot` and makes
  a pipingHot desktop icon that runs it on **Maya's own Python** (mayapy:
  PySide6 with Maya, shotgun_api3 with mpToolSet), so no separate Python.
  It also remakes the **Gaffer** desktop icon when Gaffer is installed
  (user: "pipe should put a gaffer button on the desktop too").
  `uninstall.py` removes pipingHot and its icon (Gaffer's goes with
  `gaffer/uninstall.py`). Tested on Bean 2026-12-02 (Windows).
  **Before the pipe goes to students:** pipingHot is staff only, so the
  student install must leave it out.
  Development launchers: a packaged app (PyInstaller) comes next.

## Installing and updating it (DECIDED 2026-12-02)

The project lead, on a one-line terminal install for staff without Maya:
"I like that a lot."

- **Staff with Maya:** the pipe install (above). That copy updates when
  the pipe is reinstalled.
- **Staff without Maya:** paste one line into a terminal; again to update:
  - Windows (PowerShell): `irm https://github.com/prSarell/scriptDev/releases/download/pipingHot-latest/install.ps1 | iex`
  - macOS (Terminal): `curl -fsSL https://github.com/prSarell/scriptDev/releases/download/pipingHot-latest/install.sh | bash`
  `install.ps1` / `install.sh` put everything in one per-user folder, no
  admin rights (`%LOCALAPPDATA%\pipingHot`, `~/Applications/pipingHot`):
  `app\`, `uv\` (uv 0.9.5, fetches Python), `python\` (3.12), `.venv\`
  (`requirements_desktop.txt`, from PyPI, so no git), and the desktop
  icon. Removing it = deleting that folder and the icon.
- **It updates itself:** a terminal install has `app\version.txt`; on
  start pipingHot checks the release (`updater.py`) and shows **Update to
  <version>** in the status bar; one click downloads it, updates the
  packages and restarts. Versions are the commit's UTC date-time + hash.
- **The release:** `.github/workflows/release-pipinghot.yml` runs
  `build_pipinghot.py` on every change to `pipeDev/desktopDev` on main
  and updates the release `pipingHot-latest` (zip, both installers,
  version.txt; not the repo's "latest"). No secrets and no student-release
  approval: no ShotGrid key goes in (public).
- Tested on Bean 2026-12-02: the Windows install from the local zip (22 s,
  Python 3.12.12, PySide6 6.8.1, shotgun_api3 3.10.5), the update from a
  stand-in release, the window on uv's Python. **Not yet:** the real
  release (exists once this reaches main), the macOS script, an
  RMIT-managed staff laptop (scripts or uv may be blocked).
- **The ShotGrid key** for staff without Maya: `mpPipe_desktop.json` in
  `~/.mpPipe/`, handed over separately, until teachers sign in through
  Autodesk.

## Sequences, assignments, milestones and templates (DECIDED + BUILT 2026-12-02)

The project lead: "On the film folder tab I would like to be able to define
due dates and milestones for the project that get passed onto shotgrid ...
an RMIT project would have sequences like a film ... and sequences that
were assignments. We need to treat assignments and sequences slightly
differently."

- **Staff name every sequence**, any number of them, each **Film** or
  **Assignment** (ShotGrid's Sequence Type field, empty on the site today:
  values Film / Assignment).
- **Film sequences:** staff add a number of shots; add or omit shots later.
- **Assignment sequences:** one shot **per student on the project, named
  exactly their student number** (`s1234879`, user: "just s1234879"), the
  student assigned to its Tasks. Any student added to the project gets a
  shot in every assignment automatically (People tab Save; students added
  on the ShotGrid site are caught by Check / Build).
- **Removing students** (People tab, already built): their shots go to
  **Omitted** (user: "Omit is fine"), never deleted; re-adding restores.
- **Staff add and omit shots** as needed in the tool. Omit never deletes.
- **Dates:** one due date per milestone. Assignments have one due date.
  Film sequences may have their own milestones ("not essential").
  Milestone names are defined by staff when creating the project. No flow
  down to shot Tasks for now. On ShotGrid: milestone Tasks (Task.milestone
  + due_date) on the Sequence, or on the Project for project milestones.
- **Tasks per class:** check boxes for which Tasks shots get, per class,
  plus staff's own Task names.
- **Templates:** staff save the design of a successful project (sequences,
  assignments, Tasks, milestones) as a template to start new ones from.
- **Decided with it (2026-12-02):** templates **shared on H**
  (`H\_pipingHot\templates\<name>.json`); the Task check boxes are
  **departments**, each bringing the Tasks the pipe publishes to (Layout:
  Layout; Animation: Blocking, Final; FX: VFX; Lighting: Lighting;
  Modeling: Model, Environment; Rigging: Rig; Creature; LookDev), staff's
  own shot Tasks on top; templates keep **milestone names only** (dates
  entered per project).
- **Built:** `sg_design.py` (no Qt; `test_design.py`, fake ShotGrid in
  `fake_shotgun.py`) and `design_panel.py`, the **Project design** panel
  in Film folders: departments, own Tasks, a Sequences table (name, Film /
  Assignment, shots, milestone, due date), project milestones, **Start
  from template / Save as template**, **Save design** (into the film's
  `pipeline.json`, key `design`) and **Apply to ShotGrid** (shows the plan,
  asks, applies, then Check runs for the folders). A film sequence's shot
  count counts every shot made, omitted ones too, so omitting one by hand
  isn't undone by Apply. The first Apply asks to change three **site
  settings** once: Omit added to Shot statuses (the Status exists), Film
  and Assignment added to Sequence Type. People tab Save makes / omits /
  restores assignment shots for the students added or taken off. Shots &
  assets uses the design's Tasks, refuses numbered shots in an assignment,
  and has **Omit / Restore shot(s)**. `h_sync` makes no folder for an
  omitted shot (one it has stays). Smoke-tested read-only on NWF; nothing
  applied to ShotGrid yet: the first Apply is the hand test.
- **Pipe change this needs:** shot names repeat across assignments, so
  Publish / renderSub must find a ShotGrid shot by name **and sequence**
  (`publishTool_camera.find_shotgrid_shot` refuses duplicates today), and
  shotSub's list shows "<sequence> / <shot>".

## Still open

- Code signing: the terminal install runs no unsigned app (it's Python),
  but managed machines may still block PowerShell scripts or uv.
- Teachers need Manager (or Admin) on the ShotGrid site to add people to
  projects and create shots; check each teacher's permission group.
- The mirror between the T7 H and the shared H (SharePoint / Dropbox),
  see `pipelineFollowUps.md` "H storage plan".
