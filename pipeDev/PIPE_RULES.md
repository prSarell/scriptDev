# Pipe rules: read before changing the pipe

These are the standing rules for the film pipeline (`pipeDev/`, the
mpPipe / mpLayout / mpModel shelves). They apply to everyone, people and
Claude sessions alike. The **why** behind each one is in
`filmPipeline_spec.md`. The current review and Stage 2 direction are in
`pipelineReview_stage2.md`.

If a rule here gets in the way of a fix, **stop and ask the project lead**
(the repo owner). Don't work around it.

## Locked: change only with the project lead's explicit say-so

1. **The departments**, in this order: **Modeling, Rigging, Creature,
   LookDev, Layout, Animation, FX, Lighting**. They're defined once, in
   `publishDev/publishTool_api.py` `DEPARTMENTS`. Environment is **not** a
   department: environments are modelled, and an environment publish is a
   Modeling publish.
2. **Build's dropdowns** (Add to list, Build into, and what each
   department offers: `BUILD_FOR` in `buildDev/buildTool_api.py`). If
   something doesn't show up in Build, fix it where it was made (how it
   was published), or ask. Never widen or reshape the dropdowns to make it
   appear.
   *Changed by the project lead, 2026-11-12:* "we need to be able to get
   any asset from any shot or department if we need it." Add to list's
   **Shot** side now lists the shots with something published by the
   picked department: its camera (Layout or Animation, whichever published
   it) and, for Animation, its Final caches. **+** adds all of them, a
   row each. The dropdowns themselves (their layout, the department list)
   are unchanged and still locked.
   *Changed by the project lead, 2026-11-25* (spec §4l): Add to list's
   Shot side has two more dropdowns, last on the row after the shot:
   **Type** (Camera, Cache) and **Item** (`scout_ABC`, `scout_USD`,
   `scout_FBX`...); **+** adds only the one picked. And `BUILD_FOR` now
   gives **every department everything** ("maybe this will change in
   testing").
   *Changed by the project lead, 2026-11-27* (spec §4n,
   `build_brief.md`): **Build into is removed.** Build loads its list into
   the open scene whatever the project is; the shot comes from where the
   scene is saved; one shared list per shot for every department; no
   "Keys from" dropdown; no scene-vs-project banner in Build. **Add to
   list** (with its Shot-side Type and Item, then **Load list**, - and
   +) is now the only row of dropdowns, and that layout is the locked
   one. Built 2026-11-27.
   *Changed by the project lead, 2026-11-30* (spec §4o): **one list per
   department**, and a department's list is what its newest publish of
   the shot holds (`_contents.json`). The open scene gets the list of the
   department whose folder it's saved in, and only that: "If nothing is
   published by lighting there is nothing to build from lighting." **Load
   list** adds the picked department's list for the picked shot. Build
   writes no list to H; the shared list is gone. The dropdowns themselves
   are unchanged.
   *Changed by the project lead, 2026-12-09* (spec "Lighting publish"):
   the Shot side's **Type** has **Lights** (a shot's Lighting publish), for
   Department Lighting only, since only Lighting publishes it. Any shot's
   lighting builds into any shot. Lighting publishes no list: Load list
   for Lighting says to use Type Lights.

## Design rules (the pipe's backbone)

3. **H holds only publishes** and is the source of truth. Nothing saves to
   H except Publish. (Build's shared list on H, the 2026-11-27
   exception, went with spec §4o on 2026-11-30: a department's list is
   now its publish's contents, so H holds publishes only again.)
4. **Build is the only way in, Publish is the only way out.**
5. **The ShotGrid entity defines the thing; the folder decides where it
   goes.** Working file names are free; Publish names the output.
6. **Iterative and Final are the same publish.** Approval only adds that
   department's caches and outputs.
7. **Unpublished work is the student's job.** An iterative publish is how
   work moves between machines.
8. **Paths work from any drive** via `$PIPE_SCRATCH`. Never hard-code a
   drive letter; H and scratch are settings.
9. **Refuse, don't warn, when a student goes off-pipe**, and give them a
   button that fixes it. (Exception, still OPEN: Publish's scene-vs-project
   check only warns.)
10. **Film-specific choices go in data** (`pipeline.json`, `rig_rules.py`),
    not in code.
11. **Build for the shared-server target.** H may be the T7 stand-in, a
    **SharePoint** library, or a **real server** (UNC path such as
    `\\server\share`). Swapping one for another must be a settings change
    only. See "Storage targets" below.
12. **Published files are clean**: no namespaces, no unused shaders, in a
    stamped pipe group, read-only.
13. **Publish refuses scenes with unknown script nodes**, so an infected
    student scene can't reach the shared H.
14. **No work happens on H, including the pipe's own.** (Project lead,
    2026-11-30, restating spec §1.) H holds the whole film; a student's
    scratch is small and holds only what they're working on, and working
    off H "is a massive slow down at RMIT". So:
    - Build copies only the versions a scene uses onto scratch, never
      the whole film, and Maya never reads files live off H.
    - Publish builds the whole publish on scratch (exports, edits,
      caches, checks) in a staging folder (`<scratch>\_pipePublishing\`,
      laid out like H), then copies the finished files to H and locks
      them (`publishTool_api.Staged`). H only ever receives new, complete
      files, the published scene last; if anything is already there it
      refuses and copies nothing. The staging folder is removed after
      every publish, failed or not. The one delete on H: if the copy to
      H itself breaks halfway, the files that publish just copied are
      removed again.
    - New publish code writes to the plan's paths inside `Staged`, never
      straight to H. To read something already on H from inside (e.g.
      another asset's textures), use `publishTool_api.on_h(path)`.
    - Still writing on H directly: an asset's remembered output formats
      (`publishTool_outputs.remember`), the Studio Library backup
      (parked), and renderSub finishing a render copy that broke off.
15. **Publish gives Maya back once the files are made.** (Project lead,
    2026-12-11: "I am spending way to much time waiting for publishes vs
    actually working".) From the Publish window, the staging folder goes
    to H in a background process (mayapy, `publishTool_handoff`), not in
    Maya: the send keeps rule 14 (added, locked, scene last, taken back on
    a failure), and the ShotGrid Version is only made once the files are
    on H. Scout shows the upload; Maya says when it's on H and ShotGrid
    (or not), and the Publish window reports any it missed while closed.
    A publish on its way holds its version number. Headless callers and
    tests still publish inline. "Done" still means on H for everyone: the
    Publish window says "on its way", never "published", until then.
    renderSub's Publish too (2026-12-13, a 2,839-frame render held Maya 7
    hours on Drive: "Students cant work like this and even if we move to
    a local server model it won't be as fast as using the T7"): it hands
    the version to Scout's worker (`scout_worker.py`), which outlives Maya.
    shotSub's ShotGrid upload and Publish's Studio Library backup too
    (`publishTool_handoff.queue_call`, 2026-12-13). **Nothing that sends to
    H or uploads to ShotGrid runs in Maya's main thread.**
    Scout controls uploads (2026-12-13): Pause and Kill act between files
    (`hfs.set_control`). Killing a render upload asks: keep the frames on
    H (Restart carries on, renderSub's copy skips what's whole) or delete
    them (taken back). A Publish window upload is always taken back: half
    a version is no use. A render upload that stopped (Maya closed) offers
    Restart, or Kill > Delete to take its frames off H
    (`hfs.take_back_folder`: only an unfinished, unpublished version).
16. **A shot's frames are the ones the edit uses, wherever it starts.**
    (Project lead, 2026-12-14: "We aim to have every shot start at 1001
    but not every shot will.") pipingHot's edit publish turns the EDL's
    cut points into the shot's own frames (the clip's first frame, from
    its ShotGrid Version, plus the cut point); renderSub, Set Range, Build
    and the caches use them by default, and the artist can override. No
    tool assumes the cut starts at 1001. Spec §4q.

## Storage targets

The pipe must work with H on any of these. Code that touches files on H
must not assume one of them.

| Target | Path looks like | Watch out for |
|---|---|---|
| T7 stand-in (NTFS) | `G:\H` | the reference setup today |
| Server (SMB share) | `\\server\share\H` or a mapped letter | UNC paths have no drive letter; permissions set by IT, not by read-only flags; many students writing at once |
| SharePoint | `rmiteduau.sharepoint.com/sites/NotWorthFixing`, `General/NWF_SHF` | OneDrive sync as the pipe's H was REJECTED 2026-11-30 (each machine gets its own copy; done isn't done). For now publishes reach it by a one-way mirror from the T7; a direct (Microsoft Graph) pipe is planned on its own branch. Colleagues have add-only permission there, so Publish must never edit or delete on H (rule 14) |
| Dropbox | a shared folder on the project lead's Dropbox, reached through the pipe's own Dropbox app | DECIDED 2026-12-01 for colleague testing while the SharePoint app registration waits on IT. Direct upload/download (never Dropbox desktop sync as H). No add-only level: anyone with edit access can delete or overwrite through the Dropbox website or app; accepted ("the staff are mature enough ... Better to get the pipe being tested and developed even if we loose some data"). The pipe itself still only adds (upload refuses an existing name). A shared folder counts against every member's storage |

Code that already depends on storage behaviour:
- hardlinks for rigs (`buildTool_api.link_version`). These are made on
  scratch, so they only matter if scratch itself is ever on a server;
  Build falls back to a copy;
- read-only locking (`_lock`, `_lock_publish_folder`);
- "latest" by creation time (`buildTool_api.publish_time`);
- version numbering (next free `v###`);
- Studio Library backup/restore (`pipeStudioLibrary`).

Hand tests for each target are in `handTests.md` section K.

## Working rules

- **Branch and pull request.** Never push to `main`; it's protected. One
  branch per task, e.g. `pipe/rollback-default` or `test/handtests-c`.
- **Run the tests before opening a PR**: `mayapy pipeDev/run_tests.py`.
  Say in the PR how many passed.
- **`mpToolSet/` and `studio4AnimToolset/` are student releases.** A
  change there is published to students when it's merged. Only touch them
  when the task is a release, and say so in the PR.
- **The pipe never goes into `mpToolSet/` or `studio4AnimToolset/`.**
- **Never commit credentials.** ShotGrid keys live in
  `shotSub_config.json` / `mpPipe_desktop.json`, which are gitignored.
  Send them privately.
- **Don't open student scene files you haven't checked.** Scan `.ma` / `.mb`
  for script nodes first (some carry the `maya_secure_system` and
  `vaccine` scene viruses).
- **Keep the docs honest.** New decisions go in `filmPipeline_spec.md`
  labelled DECIDED / OPEN / SUGGESTION, and to-dos go in GitHub Issues or
  `pipelineFollowUps.md`.
- **Use `maya.cmds` and PySide6 / shiboken6.** No pymel, no PySide2. Code
  must run in Maya 2025 and 2026.
