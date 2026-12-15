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
  3. Never create ShotGrid people itself. Staff may add whoever they
     need ("Students never get this tool. This is staff only. they should
     be able to add whom they need", 2026-12-03), but the dsc site signs
     people in with Autodesk accounts and refuses any API key ("User
     promotion to active is permitted only for Identity Users": tried on
     Gina Moore, Luke Richardson and Lily Moloney, 2026-12-03). So
     pipingHot makes the CSV and staff upload it on the site's People
     page, as was done on the old nfw site (all its students were created
     by Patrick's own login). User 2026-12-03: "it just needs to be able to
     create a csv document from an exel document that shotgrid will read
     and export it to a place a staff member can upload manually."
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
- **BUILT 2026-12-07: Sign in to ShotGrid, for every tool** (user: "make
  the shotgrid login happen through pipingHot and then that filters out
  to all the tools"; prompted by a tester whose Project Tool couldn't see
  ShotGrid while Build worked, likely an old nfw settings file).
  `sg_signin.py` (plain Python, shared with Maya: the pipe install copies
  it to Maya's scripts too) does ShotGrid's app sign-in, the one
  Autodesk's Toolkit uses: POST `/internal_api/app_session_request`, the
  browser opens its url, the person signs in and approves, PUT
  `.../<id>` until approved gives a session token. Checked on dsc
  2026-12-07 (the request works). Saved per person, per computer, in
  `~/.mpPipe/shotgrid_session.json` with the site (`sg_signin.SITE`, the
  one place to change it), name, ShotGrid login and RMIT ID
  (`sg_rmit_id`). pipingHot's status bar: "Signed in: <name> (<RMIT ID>)
  on <site>" + Sign out, or Sign in to ShotGrid. **It asks as it opens**
  when nobody is signed in, or the saved sign-in has expired (user
  2026-12-07: "make pipingHot ask me to sign in on start").
  - **Sign-in screen (BUILT 2026-12-09, hand test pending):** the tabs sit
    behind it until you're signed in **with an RMIT ID** (user 2026-12-09:
    Chris testing on his own machine). Signed in but your ShotGrid person
    has no RMIT ID: type it there, once (`sg_people.claim_rmit_id`: only
    while yours is empty, not someone else's, and a student's must match
    their login). After that only staff change it, on People.
  - **No per-computer login any more (2026-12-09):** the People tab's
    "This computer's RMIT ID" (`shotgrid_as`) is gone, and `who()` never
    falls back to it or the Windows login: who you are is the sign-in's
    RMIT ID, else the tools refuse with an **Open pipingHot** button
    (Project Tool, Build, Publish). `publish_as` stays, for staff testing.
  - **Maya:** `shotgridConnect.get_connection` uses the session (as that
    person, on that site, whatever `shotSub_config.json` says) when
    there is one; without the pipe it works as before (the student
    toolset's shotSub, shared key). The pipe refuses without a sign-in:
    `_shotgrid()`, Publish (before anything reaches H), Project Tool and
    Build at open (Build asks ShotGrid once per window). `who()`: the
    signed-in RMIT ID (after `publish_as`), nothing else (2026-12-09). No
    sign-in, or no RMIT ID on the person = refused, with the fix.
  - **pipingHot's own tabs still use the shared key** for now (People
    creates and edits people, which needs the script's rights). Next:
    move them to the sign-in where the site's permissions allow.
  - **Students' RMIT ID:** the RMIT ID field, else their student number
    from their login / email (s4090889@student.rmit.edu.au), so a student
    whose field is still empty isn't refused (user 2026-12-07: "piping
    hot can harvest the student numbers from their emails"; e.g. Jax
    Molaeb, field empty).
  - Tests: `run_tests.py` gives the tests a stand-in sign-in
    (`MPPIPE_SIGNIN_FILE`, `test_only`); `test_sg_signin.py` fakes
    ShotGrid's replies. Real sign-in in the browser hand tested
    2026-12-07 (Patrick). **Not yet:** an expired session, Chris's machine.

## Project owners (DECIDED + BUILT 2026-12-07)

- **Rule:** "Only the person who created the project can add shots
  sequences and assets." And for a class shared between teachers, the
  creator "can add another person with the same permissions as
  themselves" (user 2026-12-07).
- **Kept on the ShotGrid Project** (decided over pipeline.json on H: who
  you are never comes from the storage): `sg_creator` (Creator, one
  person) and `sg_owners` (Owners, the creator plus anyone added).
  ShotGrid's own `created_by` can't say: pipingHot makes projects with the
  script key, so they all read "rmitPipe 1.0". Create fills both from the
  sign-in (no sign-in, no new project). Not Worth Fixing, NUL and Winston
  were set to Patrick (creator + owner) on 2026-12-07.
- **Owners and ShotGrid admins** (permission group Admin) only, decided
  2026-12-07: make shots, assets and sequences (Shots tab, the Design's
  Apply), make Tasks, publish an EDL, and the People tab (reading a class
  list, people on or off the project, RMIT IDs). Everyone else is refused
  before anything is written, told who the owners are and to ask one to add
  them. Not covered (not asked): omit/restore shots, assigning Tasks,
  thumbnails, Check / Build of H folders, Pull movies.
- **Project tab, Owners line:** the owners (creator marked) and what you
  may do. **Add owner...** (any owner or admin) picks from the site's staff
  and gives them the same say, adding owners included. **Remove owner...**
  is the creator's (or an admin's) only (decided 2026-12-07); the creator
  can't be taken off, so a project always has an owner. A project with no
  owner yet: admins only; the first owner an admin adds becomes its
  creator.
- `sg_owners.py` (no Qt); `test_sg_owners.py` (27). Hand tested offscreen
  on dsc: NWF shows "Patrick Sarell (creator) (you're an owner)".
- **Limit:** pipingHot still writes with the shared key, so this holds in
  pipingHot only. On ShotGrid's web pages, the site's permission groups
  decide. User 2026-12-07: "the rule only needs to hold in pipingHot."

## Students are Artists (DECIDED + BUILT 2026-12-07)

- **Rule:** "Students are always added as artists by default" and "The
  project owner can reset the students permissions via pipingHot at any
  time" (user 2026-12-07).
- A student added to a project on the People tab (Add person, ticks, a
  class list) is set to the **Artist** permission group, unless an owner
  picked another group for them first. The Save / Add confirm lists every
  group change. The People Import CSV already gave new students Artist.
- **Group column:** a dropdown on every student's row (owners only can
  Save it, like the rest of People). It offers the site's people groups,
  Artist first; **Admin is never offered** (an admin can change every
  project in pipingHot). A student already Admin shows it but can't be
  given it. Staff's groups are left to the site.
- A ShotGrid permission group is **site-wide**: changing it on one project
  changes it on every project the student is on.
- `sg_people.permission_groups / plan_groups / set_groups`; tests in
  `test_desktop_tabs.py`. Driven offscreen on dsc (NWF): Jax Molaeb's box
  shows Artist; changing it notes "will be Artist - Cut Publisher..." and
  Save asks first (answered No, nothing written).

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
    untick to add / take off (Project.users add/remove; students added
    become Artists, 2026-12-07); **Add person...** finds one person on the site by RMIT ID,
    login, email or part of a name and adds them (picks if several match;
    no match = add them on the ShotGrid site first, never created here);
    **Remove** takes the selected people off (user 2026-12-02); both act
    straight away after one question (see "Projects, People, ..." below).
    Type staff RMIT IDs; **Fill in RMIT IDs** fills students'
    from their logins; **Class list CSV** ticks the listed students on
    ShotGrid, lists who isn't on ShotGrid yet (never created here), offers
    to untick students not on the list. Save refuses clashing or malformed
    IDs. **Changing an RMIT ID someone has published under** (a Version
    named `_<id>_`) asks first: their old publishes stay under the old
    ID, so their work splits in two (user 2026-12-09).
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
    ShotGrid Cut on the **Sequence picked in the tab** (code = the file
    name; revision = version; EDL attached) with a CutItem per shot in edit
    order, whatever sequence the shot is from. **The sequence must be
    picked (DECIDED 2026-12-07):** the dropdown starts blank and Publish
    stays off until one is chosen; it's never guessed. (Before, the edit
    was split into a Cut per shot's own sequence: NWF's v001 became a
    SEQ010 Cut with a hole and a separate 2-shot EAP_010 Cut, "the wrong
    sequence".) And (ticked by default) the shots' `sg_cut_in/out/duration/
    order`. Source frames as the EDL gives them (shot movies start at 0,
    like NWF's cut fields); edit in/out from 1. The login is the
    signed-in RMIT ID (editable).
    **Changed 2026-12-14 (spec §4q):** the CutItems and shot fields now hold
    the shots' own frames (clip's first frame + the EDL's cut point; the
    Cut is marked `[shot frames]`), and Relink links the most finished movie
    that holds those frames, because RV plays them against each Version's
    First Frame.
    **Cut movie (DECIDED + BUILT 2026-12-14,** lead: "We should add an
    option to add a mov to the EDL upload in pipingHot"): an optional
    `.mp4` / `.mov` box (Choose, or drop it on the tab). It goes to H beside
    the EDL under the same name (`..._edit_v###.mov`), and to ShotGrid as a
    Version named after the Cut, on the Sequence, set as the Cut's own
    movie (`Cut.version`), uploaded from where it was exported. It's never a
    shot's movie, so the pull and Relink ignore it. A failed upload is
    reported and the Cut still publishes. Optional so an EDL-only publish
    still works.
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

**Updated while open: refuse, with Restart (DECIDED + BUILT 2026-12-14).**
A running pipingHot keeps the code it started with. On 2026-12-14 the
pipe's installer replaced its files a minute after a window was opened, and
two edits (v005, v006) went out with the old code (clip frames, unmarked, no
cut movie). Lead: "that's a problem - can we fix that?" So pipingHot
fingerprints its own `.py` files when it opens (`updater.code_stamp`) and
checks every 20 s and before every job. Once they differ, a bold **Restart
pipingHot (updated)** button shows in the status bar and every action is
refused ("Nothing was done: restart it"), never run with the old code.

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

## Projects, People, spreadsheets, thumbnails (DECIDED + BUILT 2026-12-02 night)

User's list (2026-12-02, evening), all built on `pipe/desktop-tool-ui`:

- **"Film" is "Project"** on Film folders ("so it can be a class or a
  film"): the label, **New project...**, the dialog and its messages.
- **What a project is, first:** New project starts with "It's a:"
  **Class / Film / Major project / WIL / PhD research / Research** (folder
  codes `CLA` / `SHF` / `MP` / `WIL` / `PHD` / `RSH`, the last three added
  2026-12-07: WIL is RMIT's student programme with real-world clients;
  `GSF` is still read in old names but no longer offered). The type is in
  the folder name (no label on Film folders: the medium dropdown took its place, user 2026-12-02). A new ShotGrid project gets it as
  its Type (Class / Film / Major Project added to the site's list once; if
  ShotGrid refuses, the project is made without it). `MP` (was `MAJ`;
  pipingHot's first code; changed 2026-12-07 to match the Maya shelves, user:
  "can we use MP for major project like the tool shelves in maya?").
- **Medium:** Stop-motion / 2D / 3D / AI / Mashup ("We need to be able to define if
  a project is stopmo 2D 3D or AI on the first tab"; Mashup added the same night): a dropdown beside the
  project (and "Made in:" in New project), saved in `pipeline.json` as
  `"medium"` as soon as it's picked. Not on ShotGrid yet.
- **Project due date:** its own box next to New project, editable as soon as a project is picked (even before it has its own ShotGrid project; user 2026-12-02). Saved in the
  design as soon as it's a full date (YYYY-MM-DD), and on ShotGrid as a
  "Project due" milestone Task (no entity) at the next Apply: ShotGrid's
  Project End Date can't be set through the API. Templates drop it.
- **Project thumbnail:** drop an image on the box at the top right of Film
  folders. It's kept on H, numbered, never replaced
  (`<project>\_pipingHot\thumbnails\<project>_thumbnail_v###.png`), and
  set as the ShotGrid project's thumbnail. `_pipingHot` doesn't count as a
  built project (a borrowing project stays refused).
- **Dates are day first** (user 2026-12-02: a due date typed 30/06/2027
  was silently not saved, so Apply put nothing on ShotGrid): every date
  box takes 30/06/2027, 30-6-27, 30.6.2027, 30 June 2027 or 2027-06-30,
  shows 30/06/2027, turns red when it can't read the text, and stores /
  sends YYYY-MM-DD (`sg_design.parse_date`). Never month first.
- **Clear thumbnail:** right click the thumbnail box ("if you don't like
  the image you dropped there"). H stays add only: a numbered
  `<project>_thumbnail_v###.cleared` marker is added (the images stay), and
  the ShotGrid project's image is cleared.
- **People:** the "Everyone on the ShotGrid site" dropdown is gone: the
  list is the project's people only. **Add person** is never greyed out
  ("You should just be able to add a person at any stage"): it loads the
  site first if it has to, and says why if the project can't have people
  yet. **Add person and Remove now act on ShotGrid straight away**, after
  one question (Remove that only unticked looked like it did nothing).
  Remove goes by who's selected, not the tick box (clicking a tick box to
  select a row unticks it). Neither runs over unsaved typing on the tab.
  Ticks, RMIT IDs and the class list still wait for Save changes.
- **Edit:** drag and drop the EDL (and the .prproj / .drp) anywhere on
  the tab; a dropped EDL is read straight away.
- **Spreadsheets tab** (REPLACED 2026-12-03 by class lists dropped on
  People, see below; sheet_csv.py stays as the reader) ("drag and drop EXL spread sheets that the tool
  converts into shotgrid friendly CSV - shot grid is very particular about
  this"): `sheet_csv.py`, no Excel library (reads .xlsx itself; .xls is
  refused with "Save As .xlsx"). Pick what the rows are (Shots, Assets,
  Sequences, Tasks, People, or something else). Each sheet with data
  becomes `<name>_shotgrid.csv` beside it (never replacing a file):
  - header names matched to the site's own field names (read only), plus
    everyday words ("shot" -> Shot Code, "student number" -> RMIT ID);
    columns that aren't fields are listed;
  - no empty rows / columns, trimmed, one line per cell, straight quotes;
  - dates YYYY-MM-DD, whole numbers without ".0", ticks true / false;
  - several values in a multi-entity field joined with ", ";
  - UTF-8 without a BOM, CRLF lines;
  - refused (with how to fix it): a column with values but no header, and
    two columns with the same name.
  Then Import the CSV on ShotGrid's page for those rows. Not yet tried
  against ShotGrid's real importer: the hand test.
- **Why NUL_SHF was on NWF's project:** New film could only pick a
  ShotGrid project that already existed, and NWF's was the only one. Fixed
  (New project makes one; projects in use can't be picked; a borrowing
  project shows nothing). NUL_SHF was relinked 2026-12-03 to its own new
  ShotGrid project "NUL" (id 124, Type Film): the shared script key may
  create projects and add to the Project Type list. Nothing of NUL's was
  on NWF's project.

## Create and Project Build tabs (DECIDED + BUILT 2026-12-03)

The New project... button and its dialog were confusing (the Create
button was hidden in the dialog), so (user 2026-12-03):

- **Create** is a new first tab that only makes new projects. One line:
  It's a (Class / Film / Major project), Made in (medium), Code, Name
  (its name on ShotGrid), then a green **Create** button at the end.
  **Create always makes a new ShotGrid project** (no picking one: "if you
  are using the create page you are always building a new project"). A
  note under the line says what Create will do or why it's off (no code,
  no name, a name ShotGrid already has, a project already set up: "pick
  it on Project Build"); it asks once before making anything. A project
  already on H that shares another's ShotGrid project gets its own new
  one (relinked; its design stays). After Create, Project Build opens with
  the new project picked and checked.
- **Project Build is now just Project** (user 2026-12-07: "rename the
  Project Build tab to just Project"). The notes below keep the old name.
- **Film folders is now Project Build**: its Project dropdown picks the
  project every other tab edits (medium, due date, thumbnail, design,
  Check / Build). No New project... button any more.
- H is still set on Project Build; Create uses the same H.
- **Create also makes every software folder** (user 2026-12-03, after
  WNS_SHF came out with only pipeline.json): the film structure
  (assets\<type>, sequences, and the edit software's cuts / edl /
  shotgridMovs in every software folder), as Build would. Shots and
  assets still come from Check / Build once they're on ShotGrid.
- **The thumbnail drop box is on Create too** (user 2026-12-03): the
  image waits there (right click clears it) and is kept on H and sent to
  the ShotGrid project once Create has made it. If only the thumbnail
  fails, the project stays made. Project Build keeps its own box for
  changing a project's thumbnail later.

- **Spreadsheets are part of People** (user 2026-12-03: "spreadsheets
  drag and drop needs to be part of the people tab"). The Spreadsheets
  tab is gone. Drop a class list (Excel .xlsx/.xlsm or CSV) on People, or
  use **Class list...** (on at any time; it loads ShotGrid first):
  - everyone on it who's on ShotGrid is ticked for the project (then Save);
  - everyone who isn't goes in a CSV for the ShotGrid site's People
    Import, saved where staff choose (a Save dialog, suggesting
    `<list>_for_shotgrid.csv` in the last folder used). It's headed with
    ShotGrid's own field names (First Name, Last Name, Email, RMIT ID,
    Permission Group); students are Artists, staff's group is left blank
    for whoever uploads it. Staff upload it on the site (an invite and a
    seat each). A student with no email on the list gets
    `<number>@student.rmit.edu.au`; staff (e-numbers) never get a guessed
    email;
  - a title row or empty rows above the header are skipped, and a Name
    column is split into first and last names (last word = last name).
  - staff e-numbers are read too (the e is needed), so a staff list works.
  Not yet tried against ShotGrid's real People Import: the hand test
  (does it map RMIT ID and Permission Group?).

- **Adding people to the ShotGrid site: REMOVED 2026-12-03.** Built the
  same day (a New person dialog, and a class list offering to add who was
  missing), then taken out: the dsc site refuses API keys (rule 3).
  **Add person...** with someone not on the site now says to add them on
  the ShotGrid website, or drop a class list for the CSV.

- **Edit > Pull movies** (built 2026-12-03, user: "pull movs from shotgrid
  into the premier or da vinci folders for updating cuts and edls").
  `sg_movies.py`: each shot's movie from its ShotGrid Version to scratch
  `<film>\premiere\shotgridMovs\<SHOT>.mp4` (or `davinciResolve\`), same
  name every time, replacing the old one (working copies; H is never
  written, ShotGrid is only read). Which movie: the **most finished**
  (agreed 2026-12-03): Lighting, then FX, then Animation, then Layout; or
  one department. Camera movies and other Tasks only if there's nothing
  else. `.pulled.json` records what each one is. Not yet hand tested:
  the edit picking up a replaced file in Premiere and in Resolve.
  **Pick shots (user 2026-12-07):** after Check ShotGrid each shot with a
  movie has a tick box; Pull takes only the ticked ("Pull 3 ticked"), an
  up-to-date one included (ticking it asks for it again); nothing ticked
  pulls every missing or out-of-date one, as before. **Hand tested 2026-12-07** (NWF, ticked
  shots): "mov pull worked perfectly".
- **Movies for RV (BUILT 2026-12-09, hand test in RV pending):** RV
  plays a Cut through each CutItem's Version, and none were linked (user
  2026-12-09: "it still isn't playing in the cut on RV"). Publish edit now
  links each item to its shot's most finished movie (`sg_movies.pick`,
  the movie pull's rule: Lighting, FX, Animation, Layout, then other);
  **Relink movies** (Edit tab, owners) does the same for the newest edit's
  Cut(s) without publishing the EDL again, after new shot publishes. A
  shot with no movie stays a gap. NWF's Cut 37 (v002) relinked
  2026-12-09: 5 of 15 shots have movies. OPEN: the cut's in/out are the
  EDL's source frames (from 0) and our Versions carry no first frame:
  check in RV that the shots aren't trimmed at the wrong frames.
  **Streaming (DECIDED + HAND TESTED 2026-12-09, Cut 38 plays):** RV still didn't play SEQ010_120.
  RV tries a Version's local paths (frames, then movie) before ShotGrid's
  uploaded movie, and our publishes wrote the publish folder (on H, or a
  scratch folder since deleted) into `sg_path_to_frames`. A local path
  only exists on one machine (Chris's Google Drive H on none), so Versions
  carry **no local path**: Publish stops writing one, Relink movies clears
  them from the movies a cut uses, and **RV is set to stream** (its
  ShotGrid media setting: Streaming).

## Student version (DISCUSSING 2026-12-07, not built)

- **What students get** (user 2026-12-07: "That sounds about right"):
  sign in to ShotGrid, see their own shots and assets, pull the latest
  edit movies. None of the owner tools (Create, Project design, People,
  making shots).
- **Edit tab: Major Projects only** (user: "Only students working on their
  major projects will need the edit tab"). DECIDED: the project's type
  decides, not the student ("that is a brilliant idea"): the student
  version shows Edit only when the project picked is a Major Project
  (`_MP`; the code changed from `MAJ` to `MP` to match the Maya shelves,
  same day). A student on a class and a major project sees the right tabs
  for each.
- **OPEN:** Film (`_SHF`) projects too? Proposed, not yet answered: Pull
  movies for every student on the project; Publish EDL for **editors**
  the owners pick per project (an Editors list beside Owners on the
  Project tab), rather than ShotGrid's site-wide Artist - Cut Publisher
  group. User 2026-12-07: "I am unsure on question two right now" (still
  open).
- **Edit tab by project type** (DECIDED 2026-12-07): `_MP` and `_PHD`
  ("PHD research projects should get the edit tab"). `_WIL` runs like a
  class ("WIL will run same as a class project - 100% staff managed and
  run"): no Edit for students, as `_CLA`. Still open: `_SHF`, `_RSH`.
- **One pipingHot; the sign-in decides the version** (DECIDED 2026-12-07,
  user: "use the login process to define which version of pipingHot.
  Login as staff get the staff version log in as a student and get the
  student version"; "I think it's fine for now"). One app to install,
  update and release:
  - **Not signed in:** the sign-in prompt only, no tabs.
  - **Student** (RMIT ID `s…`, from the sign-in; from their email when
    the field is empty): the projects they're on, their own shots and
    assets, Edit on `_MP` and `_PHD` projects.
  - **Staff** (`e…`): everything, as now; the owner rules decide what
    they can change on each project.
  - Sign out / Sign in as someone else rebuilds the tabs.
  - Students never see Create, so they never make (or own) projects.
- **PARKED: PhD / research students** (user 2026-12-07: "We can fix the
  PHD issue later"). For now an `s` number always gets the student view.
  Proposed for later: an `s` number listed as a project's owner gets that
  project's staff tools.

## Still open

- Code signing: the terminal install runs no unsigned app (it's Python),
  but managed machines may still block PowerShell scripts or uv.
- Teachers need Manager (or Admin) on the ShotGrid site to add people to
  projects and create shots; check each teacher's permission group.
- The mirror between the T7 H and the shared H (SharePoint / Dropbox),
  see `pipelineFollowUps.md` "H storage plan".
