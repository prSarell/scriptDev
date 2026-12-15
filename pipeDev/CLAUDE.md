# Pipe core principles

Loaded automatically for any work in `pipeDev/`. These are the ideas the
whole pipe rests on, in the project lead's words where possible. Check
every proposal and every code change against them **before** suggesting
it. If something here seems to block a fix, stop and ask; don't work
around it.

**Before changing the pipe, read:** `PIPE_RULES.md` (the detailed rules)
and the **PICK UP HERE** section of `pipelineFollowUps.md` (where we are).
The why behind decisions is in `filmPipeline_spec.md`; the philosophy, in
full, is `pipelinePhilosophy_2026-11-30.md`.

## 1. Linear plumbing, non-linear filmmaking

- Data has a direction: assets → layout → animation/sim → cache → light →
  render → comp. That direction is what lets a film progress.
- But every stage stays live. "good film making happens in a non linear way
  at all stages of production." Discoveries anywhere change things
  anywhere, late changes included.
- **"The goal is not perfection, the goal is authenticity."** The pipe
  never punishes someone for changing their mind late.
- So: newer information is **offered, never forced**; orders and load modes
  are **defaults, never gates**.
- Don't read "a pipeline is a sequence of handoffs" too literally.

## 2. Artists are trusted to solve problems

- "Artists solve problems creativly and they find unexpected uses for
  things. We need to support that."
- Every published file type is available to every department. Any
  department can bring in anything, and any department can make a
  referenced asset live.
- Publish doesn't gate-keep the craft. It checks what would break the pipe
  for others (missing files, name clashes, script nodes), not the quality
  of the work: "The students can check and fix their own UV's I don't
  want to gate-keep publishes that way." (2026-12-01)

## 3. Storage: H holds the film, scratch holds your work

- **H** (shared) holds the whole film and only publishes. It's the source
  of truth.
- **Scratch** (each person's own drive) is small: "Students have small
  drive space on scratch so can't run a whole film there." It holds only
  what that person is working on.
- **No work happens on H, the pipe's own processing included.** Working
  off H "is a massive slow down at RMIT". Build copies only the versions a
  scene uses onto scratch; Publish builds everything on scratch and only
  sends finished files to H (PIPE_RULES rule 14).
- Build is the only way in, Publish the only way out.
- Students manage their own scratch; the tools show what's published. No
  cleanup tools.
- **Sending to H never holds the artist up.** Every upload to H runs in a
  background process, never in Maya: "Students cant work like this and
  even if we move to a local server model it won't be as fast as using
  the T7" (2026-12-13). Scout shows it; Maya says when it's done.
- H must work as the T7, a server, SharePoint or Dropbox with no tool changes, and
  must behave like one shared drive: when Publish says done, it's on H for
  everyone. OneDrive (or Dropbox desktop) sync as H is rejected; online
  storage is reached directly (upload / download), never through sync.

## 4. Nobody overwrites anyone else's work

- Everyone publishes into their own folder, `scenes\<department>\<login>\`
  (RMIT staff or student number). Every publish is a new numbered file;
  nothing on H is edited or deleted.
- ShotGrid defines things (who people are, what assets and shots are
  called, a Version per publish); folders decide where things go.

- **Who you are is the pipe's login** (e131988, s1234567), the name every
  publish uses. ShotGrid finds the person by it (HumanUser.sg_rmit_id); no
  tool asks for a student number or email (2026-12-01: "I don't want shot
  sub to define how I get to shotgrid like it use to. It wasn't a great
  work flow for the students").
- **You sign in to ShotGrid as yourself, once, in pipingHot, and every
  tool uses it** (2026-12-07: "make the shotgrid login happen through
  pipingHot and then that filters out to all the tools"). The sign-in
  decides the site and who you are (your RMIT ID from ShotGrid). **No
  tool works unless you're signed in:** "If he's not properly logged in
  or connected to shotgrid none of the tools should work."
- **The login only ever comes from that sign-in** (2026-12-09): never
  the Windows login or a per-computer setting, so no folder is ever named
  after a computer's user. pipingHot shows only its sign-in screen until
  you're signed in with an RMIT ID. An RMIT ID shouldn't change once
  someone has published under it (their work would split in two folders):
  People asks first.
- **A project belongs to whoever created it.** "Only the person who
  created the project can add shots sequences and assets" (2026-12-07);
  the creator can share it with another teacher, who gets "the same
  permissions as themselves". Owners are kept on the ShotGrid Project
  (pipingHot's Project tab); ShotGrid admins can always step in.
- **Identity never comes from the storage.** Google Drive's sign-in (a
  personal Gmail, because Google wouldn't take RMIT emails) is only for
  reaching H. "Google is a temporary fix and we will be shifting the pipe
  another cloud server that will work with his RMIT email" (2026-12-07):
  moving H changes the storage sign-in, never who you are.

## 5. Structure is the same everywhere

- Every software folder in a film (maya, houdini, substancePainter...)
  has the same `assets\<type>\<asset>\` and `sequences\<SEQ>\<SHOT>\`
  layout. Only Maya makes Maya projects.
- Scratch mirrors H's folders 1:1, but never makes `scenes\<login>` on
  scratch.
- Hand-offs between programs go to
  `<app>\<asset|shot>\<login>\from<SourceApp>\`.

## 6. Off-pipe: refuse, with a fix

- When a student goes off-pipe, tools refuse rather than warn, and give a
  button that fixes it. Never let a problem through Publish (namespace
  clashes, unknown script nodes).
- Off-pipe files a scene uses are brought on pipe by Publish, not refused:
  every texture and MetaHuman DNA file, wherever it was assigned from on
  scratch, is copied into the publish and the published file points at that
  copy, so whoever Builds it gets them (project lead, 2026-12-01). Files
  already on pipe (Build's copies of published files) are pointed at where
  they're published, not copied again (confirmed 2026-12-01).
  A UDIM set is one texture: every tile travels, in every format the pipe
  writes (project lead, 2026-12-01: "account for UDIM workflows").
- Departments and Build's dropdowns are locked: fix things where they were
  made, never reshape the dropdowns.

## 7. Frame ranges come from the edit, in the shot's own frames

- "We aim to have every shot start at 1001 but not every shot will"
  (2026-12-14). Never assume the cut starts at 1001: the edit says which
  of the shot's frames it uses, and only those are rendered and cached by
  default ("save render time by only rendering the correct number of
  frames"). The artist can always override ("there are times when we need
  to over ride that like with 170 or 010"). Spec §4q.

## How to work on the pipe

- When the project lead states a principle in passing, add it here (and
  to PIPE_RULES if it's a rule) in the same commit.
- If a proposal conflicts with anything above, say so before making it.
- Maya 2027 only. Test with `mayapy pipeDev/run_tests.py`
  (`MAYA_SKIP_USERSETUP_PY=1`). Never push to main; commit and push pipe
  work to its branch as it's done.
