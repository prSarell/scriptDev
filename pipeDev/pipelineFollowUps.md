# Film pipeline — follow-ups (from the 2026-10-21 reflection and review)

Collected from the morning check-in, the code review of the rig publish and
Build work, and everything built during the day. Details and decisions live in
`filmPipeline_spec.md` (section numbers below); this is the to-do list.

Status: **[ ]** to do · **[?]** needs your decision · **[x]** done

---

## 2026-12-14: the shot's own frames from the edit (spec §4q)

- [x] **SEQ010_170 rendered the wrong frames.** The edit used 1075-1140
      (frames 74-139 of its movie) but the pipe only took the length from
      1001, so renderSub rendered 1001-1066. Rule loosened (lead: "We aim to
      have every shot start at 1001 but not every shot will"; PIPE_RULES 16,
      principle 7). BUILT: movies record their frames on the Version; the
      edit publish turns cut points into the shot's own frames; renderSub,
      Set Range, Build and the caches use them.
- [x] **dsc fixed the same day**: 24 Versions got first frames (render
      records, published scenes' timelines), the pipe's 5 Cuts on project 91
      moved to the shots' own frames and marked, 17 shots' cut fields. 170 in
      edit v004 set to 1075-1140 by hand (v004 had 0-65 of the short render).
      Now: 020 = 1017-1078, 040 = 1042-1145, 140 = 1042-1118, 050 = 1025-1173,
      010 = 1001-1511.
- [ ] **HAND TEST:** renderSub on 170 shows 1075-1140 "from the ShotGrid
      edit"; render it, pull the movie, publish the edit: its log should list
      170 as 1075-1140 (frames 0-65 of its movie).
- [x] **RV cut: HAND-TESTED 2026-12-14 on the lead's Mac ("tested perfectly"),
      after the First Frame fix below.** Lead's first Mac test after the change: the cut LOADED but played
      one frame per shot. RV 2025 (`shotgrid_mode.mu`) numbers a streamed
      movie from the Version's First Frame (frame 1 when empty, minus 1 when
      "Movie Has Slate"), and plays each CutItem's in/out as those numbers.
      Fixed: the 40 movies with no First Frame got 1001 (what the conversion
      assumed); 170's item linked to its cam_v001 movie (holds 1001-1140) until
      the 1075-1140 render; Relink now picks the most finished movie that
      holds the cut's frames (`sg_movies.covers`). RETEST on the Mac, and the
      website route.

## 2026-12-13 night: handover for tomorrow

Working files (scripts, logs, comparison images) are kept in
`scriptDev\Claude outputs\2026-12-13_handover\` (untracked, not committed).

- [ ] **RV: the cut won't load from the website (DEBUG TOMORROW).** Symptom:
      on the ShotGrid site, right-click a movie > Load in RV; RV opens the
      Version, shows the clapper (cut) button, but never loads the cut.
      **The same cut loads fine from inside RV's ShotGrid review panel**
      (tested 23:15 with console recording, so the cut data is good).
      The website route sends RV an rvlink for ONE Version
      (`sessionFromVersionIDs`, e.g. 7353); the clapper then has to find
      that Version's cut, and that lookup is what fails.
      - Checked and ruled out: every SEQ010 Version since 12-08 has its movie
        transcoded and no local path; missing shots only make gaps (it played
        on 12-09 with 5 of 15 linked); RV.log shows no error (it only logs at
        session end, and the review page logs to its own web console).
      - Done: Relink movies on NWF_SHF_e131988_edit_v003 (Cut 38) twice: all
        shots with a movie now link their newest one (130/170 renders, 060,
        070, 100 cams...). Gaps left: SEQ010_080, EAP_010_140, EAP_010_150.
      - Next: close your own RV, start RV with the recorder (below), do the
        website right-click > Load in RV > clapper, then compare with
        `rvconsole_panel_works.log` (the panel route that worked).
        Recorder: `mayapy -I rvconsole.py 9222 <out.log> 1800`, then start
        RV with `QTWEBENGINE_REMOTE_DEBUGGING=9222`. RV.ini has
        urlsReuseSession=true, so the website link should land in that RV.
      - [?] Your manual RV "Import Cut" made Cut 70 "SEQ010" on the
        **EAP_010** sequence with clips AX001-AX015 (Premiere's default EDL
        clip names), so nothing matched a shot. Harmless to the pipe (Relink
        and Publish ignore non-pipe cuts) but confusing: delete it on the site?
      - [?] Offered, not decided: every publish (Publish window, renderSub,
        shotSub) relinks its shot in the newest pipe cut in the background,
        so the cut never goes stale and Relink movies is only a catch-up.

- [ ] **2026-12-14: CAUSE FOUND, the plan below is corrected.** The scenes'
      Arnold driver Color Space was **Use View Transform**
      (`defaultArnoldDriver.colorManagement` 1), so the EXRs had the ACES
      look BAKED IN; `-outsrgb` then put a second curve on top (pale,
      washed-out movies) and my "ACES" image applied ACES twice (cyan sky).
      The batch and ARV never disagreed. Lead set SEQ010_170 to **Raw**, added
      an exposure imager (0.51, moved from ARV's display), removed Noice
      (OIDN only), and set **1920 x 804** (film's aspect, Horizontal fit).
      Test render of 1001/1070/1140 from `NFW_SEQ010_170_005.ma` (Raw) through
      OCIO ACES 1.0 SDR-video = the ARV look: `Claude outputs\2026-12-14_colourTest\`.
      - BUILT: render presets carry **imagers** (denoiser in every shot;
        exposure is the shot's own: a preset brings one at 0, a shot keeps
        its value, never removed; presets saved before imagers leave a shot's
        imagers alone). `renderPresets_api` + 8 new test checks. Lead will
        save a new preset from 170 and delete the three old ones (all
        Use View Transform; two anamorphic ones were 1920 x 816).
      - BUILT 2026-12-14 (lead: "just go for it"), HAND TEST PENDING:
        (1) renderSub refuses a driver that bakes the look in (Use View
        Transform; Use Output Transform with Maya's output transform on,
        which is MtoA's DEFAULT driver setting) with "Fix and Render" -> Raw,
        saved into the version; (2) render.json keeps the scene's colour
        (`colour`: config, space, display, view, baked); the movie and
        thumbnail go EXR -> Arnold's oiiotool (flat float EXR) -> OCIO
        DisplayViewTransform -> PNG (no Qt) -> rvio, no -outsrgb; ~1.3 s a
        frame, 4 at a time; `movie_colour` in render.json says how;
        (3) baked renders (recorded, or read from the scene copy's .ma) get
        their movie as rendered; unknown (.mb) / CM off / OCIO can't = plain
        sRGB as before; (4) right-click "Remake Movie" (local; a published
        ShotGrid Version keeps its old movie); (5) presets save the shot
        camera's fit (`cameraFit`) and set it on every non-startup camera,
        through camera1_DATA when that drives it (new Maya cameras already
        default to Horizontal). Tests: test_renderSubColour_mayapy (20),
        test_renderPresets_mayapy (43).
      - Hand test: render 170 from a scene still on Use View Transform ->
        refused, Fix and Render -> movie matches ARV; Remake Movie on an old
        version; Scout publish of it.
      - [?] The four renders ported to dsc and every earlier ShotGrid movie
        have the washed-out look: re-make + re-upload them? (not done)
      - Spotted in the 170 test frames: the rig's facial GUI board renders
        (right of frame); the shot needs it hidden from render.
- [ ] **renderSub movies don't match Render View: ACES view transform (PLAN,
      not built; user: "sounds like a good solution", build later).**
      Render Current Frame shows Maya's view transform (prefs: ACEScg ->
      display sRGB, view "ACES 1.0 SDR-video", config
      `<MAYA_RESOURCES>/OCIO-configs/Maya2022-default/config.ocio`). Batch
      EXRs hold scene-linear ACEScg (correct, untouched). renderSub's movie and
      thumbnail are made with `rvio -outsrgb` (`renderSub_api.make_review_media`)
      = a plain sRGB curve, no ACES tone map, ACEScg read as Rec.709: harsher,
      over-saturated. Every render's ShotGrid movie/thumbnail so far looks like this.
      - Confirm first: in Render View set the view to Un-tone-mapped; if it
        then matches the batch movie, that's the cause. And compare
        `1_now_plain_sRGB.png` / `2_ACES_like_RenderView.png` (SEQ010_170
        v007 frame 1070) with Render View.
      - Tested: Arnold's oiiotool has NO OCIO support; a LUT baked with
        PyOpenColorIO and applied by `rvio -flut` came out far too dark/red
        (don't use). WORKS: mayapy's PyOpenColorIO 2.5.2 + MImage float read
        (`MImage.readFromFile(path, kFloat)`, `floatPixels()` via ctypes;
        copy into a fresh float32 array before `applyRGB`), ~0.7 s per HD
        frame. Prototype: `exact.py` in the handover folder.
      - Build: (1) at submit, record the scene's colour settings in render.json
        (`cmds.colorManagementPrefs`: config, rendering space, display, view;
        CM off -> none); (2) `make_review_media`: beauty EXRs -> OCIO
        DisplayViewTransform -> temp JPEGs -> rvio mp4 (no -outsrgb), middle
        frame -> thumbnail; (3) fallbacks: old renders = Maya defaults, CM off
        or no OCIO = old -outsrgb + a render.log line; (4) a "Remake movie"
        action for existing renders (published Versions keep their old movie
        until republished); (5) tests with a known-value EXR; hand test vs
        Render View; (6) student note: point RV at Maya's OCIO config to view
        EXRs the same way (not changed automatically).

- [x] **Renders brought over from the old NWF site to dsc (2026-12-13).**
      Movie + thumbnail from scratch, Lighting task, blue border, note naming
      the old Version and the frames' place on the T7 H (frames NOT copied to
      Drive, ~23 GB: ask if wanted): SEQ010_130 render_v004 (7394), SEQ010_140
      render_v003 (7395), SEQ010_160 render_v007 (7397), SEQ010_170 render_v007
      (7396). Script: `port_renders.py`. SEQ010_140/160 aren't in the cut
      (the cut has EAP_010_140 and no 160).

- [ ] **Assets left behind on the T7: republished to Drive H + dsc (RUNNING
      at hand-over).** T7 vs Drive compare (`t7_vs_drive_assets.json`):
      missing publishes for junkA, grassA, grassB, grassBladeA, fieldA, shed,
      bakedBeansCan, battery (+ hillShed, left out: user says the newest is
      already on Drive/dsc; and old `scout`-login test publishes, left out).
      Each newest version is copied to scratch
      (`assets\<type>\<asset>\scenes\<dept>\e131988\<asset>_<dept>_fromT7.ma`)
      and run through the real Publish in a GUI Maya (`republish.py`,
      results in the scratchpad's `republish_out.jsonl`, copy into the
      handover folder). Scenes virus-scanned: clean.
      - dsc: department Tasks added to grassA, grassB, fieldA, Shed, Battery
        (15) and bakedBeans_Can (3). A duplicate "bakedBeansCan" Asset I made
        by mistake (dsc already had bakedBeans_Can; Publish matches ignoring
        _ and case) was retired with its 3 Tasks (restorable).
      - fieldA env v001's 2 textures copied from the T7 to scratch's publish folder.
      - Done OK at hand-over: bakedBeansCan model v001, battery model v001,
        grassBladeA model v001 (from T7 v003), grassBladeA rig **v002**
        (CHECK: Drive already had a rig v001?), junkA model v001, grassA
        model v001. Still running: shed env, fieldA env, grassB model (420 MB),
        fieldA model (518 MB).
      - Tomorrow: read the results, check each on Drive + dsc, Build one
        (junkA) in a shot to check textures resolve from Drive.

## 2026-12-09 (login only from the sign-in)

- [ ] **Hand test the Lighting publish** (built 2026-12-09, spec "Lighting
      publish"). In a shot scene with lights (an HDRI skydome too):
      Publish, Department Lighting, +, Publish. Check H has
      `scenes\lighting\<login>\<shot>_<login>_lighting_v001.json` and the
      HDRI in `sourceimages\<login>\`, and the ShotGrid Version is on the
      Lighting task. Then in another shot: Build, Add to list, Lighting,
      that shot, Type Lights, +, Build: same lights and render settings as
      the Render Presets tool gives, the HDRI found, Keep/Remove asked.

- [ ] **Hand test: who you are only ever comes from pipingHot's sign-in**
      (user 2026-12-09, Chris on his own machine). Built:
      `who()` = `publish_as`, else the sign-in's RMIT ID, else a refusal
      (no `shotgrid_as`, no Windows login); Project Tool, Build and Publish
      refuse with an **Open pipingHot** button. pipingHot opens on a
      sign-in screen and its tabs stay hidden until you're signed in with
      an RMIT ID; signed in without one, you type yours there once
      (`claim_rmit_id`). People asks before changing an RMIT ID someone
      has published under. Hand test: sign out in pipingHot, open the
      Project Tool (refusal + button opens pipingHot), sign in again; on
      People, change someone's ID who has publishes (cancel at the
      question). Chris: check his pipingHot says "Signed in: ... (e...)".
      **Your machine's `shotgrid_as` (e131988) in pipeline_config.json is
      now ignored**: harmless, the sign-in carries e131988.

- [x] **Hand test the Cut in RV** (PLAYS 2026-12-09, Cut 38 streaming: "it's working") (user 2026-12-09: "it still isn't
      playing in the cut on RV"). Cause: no CutItem had a Version. Built:
      Publish edit links each shot's most finished movie; Edit tab
      **Relink movies** catches the newest edit up. NWF Cut 37 relinked:
      5 of 15 shots (SEQ010_010, _110, _120, _130, _170); the other 10
      have no movie on ShotGrid yet. Check in RV that each shot starts on
      the right frame (cut in/out are the EDL's, from 0; our Versions
      have no first frame). Press Relink movies after new shot publishes.
      **Still didn't play (010_120, same day):** RV tries a Version's
      local paths before ShotGrid's movie, and ours held a folder (H or
      someone's scratch, gone for 010_010). Fixed: Publish no longer
      writes a local path; Relink movies clears it from the cut's movies;
      **set RV's ShotGrid media to Streaming**. Run Relink movies on NWF,
      then test again. Frame offsets still to check by eye.

- [ ] **Constraining a published model** (user 2026-12-09: the reference
      "prevents me" constraining the stick / backpack to a rig). Tested
      with mayapy: the top pipe group is locked by Publish
      (finish_pipe_group, the 2026-10-20 rule), so a constraint on it
      fails "Destination is locked"; the group inside (srickA_GRP,
      backpack_GRP) and the meshes take one fine. User to test again
      picking the inner group. OPEN decision: unlock the top group
      (Publish + Build for old publishes), a constrain button, or leave it.

## 2026-12-08 (Set Range, Scout Clear)

- [ ] **PR #2 (pipe/cloud-h -> main)**: lead to merge, then approve the
      student-release run (mpToolSet + studio4Anim: ps_spine Conform
      Controls, Edge Curve tool); pipingHot releases itself.
      [?] Roll `simDev/tmParticleSimToolDev/tlmParticleChain.py`'s October
      changes (Muscular Base 2, Select Keys) out to mpToolSet too?
      shotSub.py / shotgridConnect.py stay old in the toolsets on purpose
      (pipe-only now; mpPipe ships its own shotgridConnect). Install
      mpToolSet BEFORE mpPipe or pipe sign-in breaks.
- [ ] **Chris: renderSub publish on cloud H** fixed (e834c9c, WinError 267
      from os.makedirs on gdrive:); cloud zip re-uploaded 2026-12-08
      (74ba2a1). Ask Chris to reinstall and publish a render again.
- [ ] **Student tester on Gaffer (coming soon)**. Prep: tester guide
      (install order: mpToolSet zip, mpPipe zip, gaffer\install.py, Arnold
      SDK download; sign in on pipingHot; what isn't built: Gaffer renders
      in Scout, student view of pipingHot); check which Arnold SDK matches
      Maya 2027's MtoA (note says 7.5.2.0, pre-2027); add `gaffer\` to
      h_sync's structure; hand-run Send to Gaffer end to end ourselves
      first (never hand tested); Gaffer on cloud H untested. OPEN: is she
      on the Google Drive pipe or the T7? Install stays two zips (lead
      2026-12-08: "lets keep that").
- [?] Reference-publish decision (fieldB) still waiting: option 1 blanket
      vs 2 off-pipe only (see "Decisions waiting on you").

- [ ] **Hand test Set Range** (user 2026-12-08: "a set frame range button
      that sets the shots frame range to the range defined in shotgrid";
      "range and time line"). `buildDev/shotRange.py`, a button on the
      mpLayout, mpLighting and mpAnim shelves: the shot's ShotGrid range
      (edit length from 1001, as caches and renderSub use) goes on the
      playback + animation range and Render Settings' start/end. Refuses
      outside a pipe shot, with no range on ShotGrid, or not signed in.
      mpAnim: dev shelf (shelfDev/mpAnim) only, NOT in mpToolSet or
      studio4Anim; without the pipe it says it needs mpPipe. Hand test:
      reinstall the pipe + mpInstaller, open a shot scene, press it on each
      shelf.
- [ ] **Hand test Snap to Surface** (mpLayout "Snap", user 2026-12-08:
      objects then the surface last; ticked translate / rotate axes; world
      or object space; first use grass clumps onto the ground).
      `layoutDev/layoutTool_snap.py`: Drop down (ray through the pivot,
      both ways) or Closest point; Rotate tilts the object's up axis
      (+Y default) to the normal around the ticked axes; one undo; locked
      channels and misses reported. Ground must be a polygon mesh (not a
      USD stage). Hand test: grass clumps on the env ground, Translate Y +
      Rotate X Z, world. Possible next: random spin / scale, offset.
- [ ] **Hand test Scout's Clear button**: takes the PICKED finished jobs off
      the list (2026-12-10: was every finished one; running, waiting, paused stay); nothing deleted; Show > Cleared
      brings them back. Replaces Clear Deleted (deleted ones leave the
      ledger as before; the rest are hidden per machine, in Scout's
      settings).

## PICK UP HERE: 2026-12-01 (UDIMs)

- [ ] **Pipe stats, step 1 (user, 2026-12-11): publishes record themselves.**
      Every hfs.send with stats (Publish, renderSub's publish) adds one
      JSON record to `<H>\_pipeStats\<yyyy-mm>\`: total and per-file
      times, bytes, Drive requests by kind, storage kind, wifi/wired, the
      login (from the sign-in only). Data for RMIT's storage decision. First
      record (by hand): the 42 GB overnight render publish, 6 h 35 min,
      about 6 s per file whatever its size; raw logs in the zip beside it.
      Not yet: Build (downloads), tool load times, the viewer app. **No
      server comparison until RMIT gives us a test server; the T7 isn't
      one** (user, 2026-12-11). Hand test: publish anything, see the record.
- [ ] **Scout lists uploads with the renders (user, 2026-12-11): built, hand test.**
      "tracks publish uploads the same as it tracks renders. I am flying
      blind". Every hfs.send with stats (Publish in Maya, render
      publishes) keeps a live progress file in `%LOCALAPPDATA%\scout\
      uploads\`; Scout shows it in the same list (user: "as long as I can
      clear them like we can with the renders"): uploading / uploaded /
      upload failed / upload stopped (its process gone), files and GB,
      time left from the newest files (per-file time + upload speed).
      Clear and Delete work as for renders (Delete only drops the row).
      This machine only; no cancel (it would take back everything sent).
      Hand test: Publish something in Maya with Scout open on its project.
- [ ] **Publish in the background (user, 2026-12-11): built, hand test.**
      "I am spending way to much time waiting for publishes vs actually
      working." Maya is free once the files are made; a mayapy process
      sends them to H, then makes the ShotGrid Version (PIPE_RULES 15,
      `publishTool_handoff.py`). Jobs in `%LOCALAPPDATA%\scout\
      publishJobs\`. Hand test: publish from the Publish window, keep
      working, watch Scout, see Maya's message; publish twice quickly (v+1);
      close Maya mid-upload, reopen Publish (it reports the result).
      2026-12-13: renderSub's Publish also runs in the background (Scout's
      worker); hand test: publish a render, keep working, Maya's message.
      Movie only box (renderSub window + Watch dialog, off each time): a
      test render's movie to ShotGrid, nothing to H, frames deleted from
      scratch once ShotGrid has it. Hand test: tick it, publish, check
      ShotGrid + Local Versions (movie stays, frames gone).
      shotSub's ShotGrid upload and the Studio Library backup run in the
      background too (queue_call); hand test: shotSub Publish Selected,
      keep working, Maya's message, Local Versions marks it published.
      NEXT (user 2026-12-13: "we need to be able to"): Scout Kill / Pause /
      Restart for uploads: BUILT 2026-12-13 (PIPE_RULES 15), hand test:
      pause/resume a render upload, Kill > Keep then Restart, Kill > Delete,
      Kill a Publish window upload. DECIDED
      2026-12-13: Kill asks "keep or delete the frames already sent?"
      (keep = Restart carries on; delete = take them back off H). Pause
      stops between files. 2026-12-13: the killed SEQ010_010
      e131988_render_v001 upload's 86 N_noice frames deleted from the Drive
      H at the user's OK (whole render still on scratch: send it Movie only).
- [ ] **Scout Publish: Movie only box (2026-12-13): built, hand test.** Scout's
      Publish dialog has renderSub's Movie only box (off every time), so a test
      render goes to ShotGrid as the movie alone without opening its scene.
      Hand test: Scout > a finished render > Publish, tick Movie only.
- [x] **Thumbnail borders that stay (2026-12-13): HAND-TESTED 2026-12-13** (user: a
      publish's thumbnail kept its border on ShotGrid). Still open below. ShotGrid
      overwrote every border once it processed the movie; the background
      worker now waits, then puts it back (spec, "Publish thumbnail
      borders"). Hand test: a Publish window publish and a renderSub
      publish, look at the Version thumbnails a minute later. OPEN: department
      colours (pipe-owned 8 colours, pipingHot sets Step colours to match;
      Final shown another way) vs blue/green; renderSub deleting frames from
      scratch once fully on H (about 97 GB on Patrick's scratch already on H).
- [ ] **Big publishes (overnight render, 2026-12-11): offered, not decided.**
      Parallel uploads + no re-listing per file (about 6 s per file now);
      render.json last (it landed 90 min before the variance frames);
      progress in Scout; resume instead of taking back 40 GB on a late
      failure (changes "a half-sent publish never stays on H": ask);
      fewer AOVs published (denoiser inputs are 31 of the 42 GB: ask).

- [ ] **Shelves in work-flow order (user, 2026-12-10): built, hand test.**
      mpPipe, mpModel, mpRig, mpLayout, mpAnim, mpFX, mpLighting, after
      Maya's own (`shelfOrder.py`). Runs at the end of mpPipe's install and
      at every Maya startup (mpPipe's userSetup block), because mpToolSet's
      installer rebuilds mpAnim/mpRig/mpFX at the end again. Hand test:
      reinstall mpPipe, check the tabs; restart Maya, still in order;
      reinstall mpToolSet, restart, still in order. Students with
      mpToolSet only (no pipe) keep its own order (mpAnim, mpRig, mpFX):
      changing that needs a student release.

- [ ] **Sky grey again in USD caches (found 2026-12-10, fixed, hand test).**
      SEQ010_010 anim v004's fieldB cache: the sky (surfaceShader + file)
      had only Arnold's material. In GUI Maya, Arnold's pass overwrites the
      file prim, so `unlit_materials` didn't see a texture. And the preview
      pass wires the surface straight to the texture, so
      `add_preview_materials` skipped it as having no surface. Now the
      preview side gets the unlit surface first. Texture path on v004 is
      fine. Hand test: in GUI Maya, publish SEQ010_010 Animation with USD
      again (v005) and Build it in Lighting: the sky is textured. v004
      stays grey (H is add-only).
      **Backdrop Card now builds a Standard Surface** (base 0, specular 0,
      emission 1, image -> emission colour, alpha -> opacity) instead of a
      surfaceShader, so cards reach USD without the fix-up (user,
      2026-12-10). Arnold render matches the old card pixel for pixel,
      light doesn't touch it. Hand test in GUI Maya: the viewport looks
      the same as the old card. Existing cards (fieldB's sky) change only
      when the tool is run on them again and the model is republished.

- [ ] **START HERE 2026-12-02: the dress still explodes at 1001.** Anim
      v023's dress cache (published 17:37 as Animation, 971-1091, preroll
      30 / post-roll 10, export started at the sim's own start 971) shows
      "exact same problem" in Lighting: snaps into place at 1001 and
      explodes. Not yet looked at: whether the jump is in the USD's points
      (frame-to-frame movement around 1001) or in how Build/Lighting loads
      it (USD stage time, the Lighting timeline starting at 1001 while the
      cache starts at 971). Check the data first.

- [ ] **renderSub doesn't learn a cloud render's real size (found
      2026-12-01).** SEQ010_120's cached Lighting render v008 went as 3
      parts on the default guess (3.5 MB/frame); all 3 parts still say
      upload_mb 0, so the next render guesses the same.
      `FlowJob._note_upload_size` measures the part's exported USD while
      it's uploading, and these were gone before it looked. Measure it as
      soon as the export writes it (or from FlowRenderMaya.log). Upload
      itself was fine: no 10-minute error with the cached scene. v008
      published 17:14 (Version 7037).

- [ ] **Sim caches exploded at their first frame (user, 2026-12-01: the FX
      dress "just snaps into position at frame 1001 and explodes").** The
      FX scene was right (nucleus start 971, Scout v021 with preroll); the
      publish exported from 1001 by jumping there, which a live sim can't
      do. FIXED: `publishTool_anim.run_up` plays any nucleus sim (found
      through nCloth / hair / nParticle connections) from its start frame
      to the frame before the cache's first, before every format's export.
      Test `test_simRunUp_mayapy.py` matches frame-by-frame playback.
      Hand test: reinstall, publish the dress as FX again (Preroll 30 too,
      for the settling frames), Build in Lighting.

- [ ] **Animation's preroll/post-roll for FX (user, 2026-12-01: "when anim
      publishes a cache with pre and post roll that data needs to go to
      shotgrid and be stored in the pipe so fx publish knows").** BUILT:
      ShotGrid Shot fields Preroll (sg_preroll) and Post-roll
      (sg_post_roll), made 2026-12-01 on the dsc site. An Animation caches
      publish writes them; FX rows in Publish start with them ticked; Build
      in an FX/Creature scene sets the timeline to the ShotGrid shot plus
      the roll (SEQ010_120: 971-1091). SEQ010_120's fields are still empty
      (v021 predates this): the next Animation caches publish fills them.

- [x] **ShotGrid sign-in comes from the pipe, not shotSub (user, 2026-12-01:
      "I don't want shot sub to define how I get to shotgrid like it use
      to").** shotgridConnect.current_login(): config sudo_as_login (staff
      override), else the pipe's login (publishTool_api.who()) matched to
      HumanUser.sg_rmit_id (student numbers fall back to the RMIT student
      email). shotSub's Student # field and name prompt are gone; it shows
      "You: <name> (login)", and the burn-in uses the same. Publish's error
      now says to put the login in the ShotGrid user's RMIT ID field. Every
      person needs sg_rmit_id set on ShotGrid. Reinstall to get it.
- [ ] **Fill in RMIT ID for the other people on the dsc site** (only Patrick's
      e131988 is set, 1 of 7). Staff can't sign in without it (their ID
      isn't in their email); students fall back to their email. Long term
      the desktop tool does it: `pipeDev/desktopDev/DESKTOP_TOOL.md`.

- [ ] **renderSub's shot range from the ShotGrid edit (user, 2026-12-01: "can
      the renderSub tool get it's frame ranges from shot grid too
      please?").** BUILT: Whole shot and Lighting check use the edit's
      range from 1001 (SEQ010_120: 1001-1081), the timeline when ShotGrid
      has none; the window says which ("from the ShotGrid edit"). Custom,
      Every Nth and List are unchanged. Hand test: open renderSub in a
      Lighting scene, Whole shot shows 1001-1081.

- [ ] **FX publishes from a shot (user, 2026-12-01: "I want to be able to
      make an FX with the dress only"; chose the simple version).** BUILT
      `8dae702`: Publish Department FX (no longer greyed out) publishes
      the selected sim like Animation: `cache\<fmt>x\<login>      <shot>_<item>_fx_v###`, FX's own versions, ShotGrid range + roll,
      Version on the VFX task. Build: Add to list > Shot > FX lists them
      (`<item>_fx_USD`), separate from Animation's. A mesh deforming with
      no keys (nCloth, skin, cache) now caches the whole range, not one
      frame. SIMPLE VERSION: the lighter hides Scout's own dress by hand.
      LATER (user's option 1): Publish asks what the FX item replaces and
      Build hides it. Hand test: publish the dress as FX, Build in Lighting.
- [x] **ShotGrid sign-in broke 2026-12-01 14:39:** the new shotSub saved
      "e131988" in the Student # field, which shotgridConnect didn't
      understand (student number or email only), so Publish and shotSub
      couldn't sign in. Fixed `8dae702`: a staff number signs in through
      HumanUser.sg_rmit_id. Reinstall to get it.

- [ ] **shotSub on the pipe (user, 2026-12-01: "bring shotsub inline with how
      our publish tool is working... define the department the shot sub is
      coming from"; pipe-only, "our pipe will completely replace what they
      are currently using").** BUILT: Shot / Asset from where the scene is
      saved (pipeline.json's project, as Publish finds it); Department
      dropdown (Publish/Build's list, starts on scenes\<dept>\); its Task as
      Publish uses it (`publishTool_api.department_task`: Layout, Final,
      Lighting, VFX; Model, Rig, LookDev, Creature; none -> Version on the
      shot/asset only). No Link button / Project / Shot menus / Task menu.
      Versions named `<shot>_<login>_<dept>_sub_v###` (was `<shot>_v###`,
      so two people's v003 shared one Version). Checked in GUI Maya on
      SEQ010_120 and hillShed (no upload). Student # field kept: it's the
      ShotGrid sign-in Publish uses. Hand test: reinstall, playblast,
      Publish Selected Version, check the Version on ShotGrid. mpToolSet /
      studio4Anim copies NOT synced (next year's release).

- [x] **DONE 2026-12-01, hand-tested on v021: Scout's boots, hair, dress
      and MetaHuman textures show in Lighting; ShotGrid range 1001-1081 +
      preroll 30 / post-roll 10 = caches 971-1091 in ABC, USD and FBX.**
      Was: **USD caches: no textures on screen (found 2026-12-01 on v013).** In
      GUI Maya with Arnold, mayaUSDExport writes the preview and Arnold
      materials onto the same shader prims and Arnold's wins, so the
      viewport had nothing to draw (Arnold renders were fine; mayapy can't
      reproduce it). Fixed: a one-frame preview-only second export merged
      into `<material>/preview/` (`publishTool_outputs.add_preview_materials`),
      checked in GUI Maya. No MaterialX needed (user asked): preview surface
      for viewports, Arnold's own for render. Hand test: reinstall, restart
      Maya, publish Animation with USD (Cache all as USD), Build in
      Lighting: textures on screen. v013's caches stay broken; use v014.
- [ ] **Build: Caches ABC / USD / FBX ticks (2026-12-01).** "Only the
      latest" was read as each person's newest cache publish, so publishing
      only the environment hid every other cache. Now every item's newest
      cache for the whole shot, in the ticked formats (remembered, USD
      first time). Hand test: tick ABC + USD, Add to list > Shot > Cache.
- [x] **DONE 2026-12-01: sky shows in the viewport** (hillShed model v003 ->
      anim v017 USD cache -> Build in Lighting, hand-tested). Was: **Sky still grey in v015:** hillShed's MODEL on H is still v002
      (its USD has the broken sky material); the anim cache can only copy
      what the scene loads. Republish hillShed's model with USD (v003),
      update it in the anim scene, publish Animation again.
- [ ] **v014 result (2026-12-01):** Scout's MetaHuman textures show. Boots,
      hair, dress stayed Arnold-only: the preview pass names those materials
      differently, now matched through the mesh they're bound to (fixed,
      needs a v015 publish). Sky card grey: hillShed on H is still model v002
      (before the sky fix): republish hillShed with USD, Build it into the
      anim scene, publish Animation again.
- [ ] **Preroll / post-roll (user, 2026-12-01: "a check box on the publish
      tool for pre and post roll with definable number of frames - the
      artist needs the freedom to use from 1001 to 1 if required for
      preroll"). BUILT:** Publish window Preroll / Post-roll ticks + frame
      counts (off by default; preroll back to frame 1). Only the caches get
      the frames; the shot file, keys and movie stay on the timeline.
      DECIDED 2026-12-01 ("the tool needs to not depend on the framerange in
      the scene"): the caches' SHOT range comes from the ShotGrid edit (cut
      in/out or the newest Cut's duration), counted from 1001 (SEQ010_120:
      1001-1081, its timeline is 1001-1101); no edit on ShotGrid -> the
      timeline, with a warning. Caches only: the movie follows the timeline.
      Show Preroll Range / Show Shot Range button widens the timeline round
      the ShotGrid shot; Publish puts it back first. The
      cache .json records start/end plus shot_start/shot_end, preroll,
      postroll; the ShotGrid note says so. OPEN: should Build / Lighting
      trim to the shot range or use shot_start (today they just get the
      whole cache)? Hand test: tick Preroll 30, publish, check the cache.
- [x] **Publish: Cache all as ABC/USD/FBX + a question before an Animation
      publish with no cache format** (user, 2026-12-01, `70504e9`).

- [ ] **UDIMs (spec §4p): first pass built, hand test.** Fixed: Arnold
      `aiImage` with `<udim>` was refused as missing; model `.usd`/`.usdz`
      and USD caches dropped the tiles and kept scratch paths. Hand test:
      a model with UDIM textures (Painter export, file node UV Tiling Mode
      UDIM) published with USD ticked; Build it as USD in a shot and in a
      Lighting scene; check every tile shows in the viewport and render.
- [?] **UDIM questions (spec §4p):** Substance Painter export preset and
      naming, FBX/OBJ/Unreal later. (UV checks at publish: DECIDED none,
      2026-12-01, students check their own UVs.)

## 2026-11-30 (Build lists per department)

- [x] **Lists per department** (spec §4o): DECIDED 2026-11-30 after the
      user explained the pipe's two concepts (verbatim:
      `pipelinePhilosophy_2026-11-30.md`). Step 1 BUILT the same day;
      `build_brief.md` and `PIPE_RULES.md` updated.
- [ ] **Hand test step 1** (reinstall the pipe first):
      - SEQ010_120, open (or Save As) a scene in `scenes\anim\e131988\`:
        Build's label says "Animation list: SEQ010_120_e131988_anim_v008";
        scout's rig, hillShed (USD ticked) and the camera are listed; the
        shot's Alembic caches listed unticked.
      - Save a scene in `scenes\lighting\e131988\`: the list is empty apart
        from the camera ("Lighting hasn't published SEQ010_120 yet"); the
        old stray scout rig does NOT come back.
      - In that Lighting scene: Add to list > Shot > Animation > SEQ010 >
        SEQ010_120 > Load list. NOTE: anim_v008 (the newest) was published
        without caches (v007 had ABC), so today this gives scout's RIG and
        hillShed's USD, not caches. Publish Animation with ABC ticked first
        (v009), then Load list: scout's and the props' caches come in place
        of the rig, ABC ticked, USD/FBX unticked. Build, save, reopen: the
        list is what the scene has.
- [?] **A newest publish without caches** (found 2026-11-30): should
      Lighting/FX take each item's newest cache from an earlier Animation
      publish (v007's) when the newest (v008) made none, or the rig as now?
- [x] **Same structure in every software folder** (RULE 2026-11-30, spec
      §3f): BUILT 2026-11-30 in h_sync (`663a98c`): every asset/shot in
      all 11 other software folders, plus each software's assets\<type>\,
      sequences\ and the edit software's cuts/edl/shotgridMovs. Dry run on
      the Desktop skeleton matches it exactly (only its left-out assets
      listed). Also fixed: find_config read Maya 2025's (old-site)
      ShotGrid settings first. New assets come from h_sync (DECIDED
      2026-10-19: staff tool builds folders from ShotGrid), not Publish.
- [ ] **Your 2026-11-30 evening test (USD anim publish v010): 3 fixes,
      overnight.** Hand test each with the reinstalled pipe:
      1. **USD caches had no textures** (Maya viewport). They carried only
         Arnold/MaterialX materials (Arnold renders were fine, as you saw)
         and absolute `D:/...` texture paths only Bean has. Now
         `export_usd_cache` also writes UsdPreviewSurface, and
         `publishTool_outputs.finish_cache_usd` fixes the paths (plus the
         unlit/sky fix). REWORKED 2026-12-01 to your rule (Publish brings
         off-pipe textures on pipe, once; pipeDev/CLAUDE.md §6): a texture
         already published (all of v010's: Scout rig v001, hillShed model
         v002, through Build's scratch copies) is pointed at its published
         copy relatively, nothing copied again; Build pulls it with the
         cache and clearing the cache leaves it (it's the asset's). Only an
         off-pipe texture is copied, into `<cache>_textures\` beside the
         cache. Hand test: publish Animation with USD ticked, Build in
         Lighting, the caches show their textures in the viewport.
         Known gap: clearing an old rig version from scratch can take
         textures a pulled cache points at; the next Build pulls them back.
      2. **Cache menu listed ABC and USD (and old items).** Now only the
         newest: per person, the caches in their newest cache publish, in
         the formats it wrote (`api.latest_caches`). SEQ010_120 goes from
         16 entries to 7 (v010's USD). Older versions stay in each row's
         version menu; caches already in the scene always stay listed.
         Applies to Add to list's Item menu and the caches an Animation
         scene lists to compare (those now follow the newest format too,
         not ABC only). OPEN: rolling back to an older *format* (v007 ABC
         when v010 is USD only) isn't reachable from the menu now; say if
         you need it (it would mean one row per item with every format's
         versions in its version menu).
      3. **Build in an unsaved scene wiped the list (except the camera).**
         Reproduced on the T7 with today's code: caches loaded from a shot
         before saving were "another shot's"; saved in that same shot they
         became its own, under other names, and were dropped. Now they
         carry over (`_own_shot_twin`), aren't reported as "joined", and
         Build goes straight on unless something really new joined (the
         shot's camera in a Lighting scene still asks once).
- [ ] **Sky and Scout's boots missing textures** (found 2026-11-30):
      - Sky: FIXED in code. hillShed's .ma publish carries the sky
        texture fine; its USD export didn't (Maya's surfaceShader has no
        USD translation, so the material wired the texture straight to
        surface: grey). `publishTool_outputs.unlit_materials` now puts an
        unlit UsdPreviewSurface in between. Hand test: **republish
        hillShed with USD ticked**, Build SEQ010_120, the sky shows its
        texture.
      - Boots: nothing to fix in code. Scout's newest rig (v001,
        2026-10-30) predates the 2026-11-25 look fix (two `lambert3SG`s
        overwrote each other: 7 shading groups saved, 14 now, boots
        included). Build uses the newest look, so **republish Scout's
        rig**, then Build the caches again in Lighting. No recache.
- [ ] **Run h_sync --apply on the T7** (dry run 2026-11-30, needs the
      project lead's OK): 5 new assets (cabbageMothA-D, canA), 15 working
      folders, 50 structure + 1,075 other-software folders, 2,432 Studio
      Library folders. Adds only.
- [ ] **H storage plan** (DECIDED 2026-11-30): finish the T7 H pipe end to
      end first. Then a separate `pipe/sharepoint` branch, published as
      its own pipe build: the pipe talks to SharePoint through Microsoft
      Graph (no OneDrive sync, rejected), even if only to prove it can't
      work. Azure Files is the right answer but not available short term.
      Ask RMIT IT for the Graph app registration early (long lead).
      Write-up for IT: Claude Doc "Why SharePoint can't be our H drive".
      SharePoint H = `rmiteduau.sharepoint.com/sites/NotWorthFixing`,
      Documents > `General/NWF_SHF` (Teams site; skeleton uploaded).
      Permissions left at Members = Edit for now: an "add only" level
      breaks failed-publish cleanup (needs Delete on H) and the Studio
      Library backup (overwrites on H). Safety net = version history +
      recycle bin. Design real locking on the SharePoint branch (cleanup
      in a temp folder, or the pipe app writes and people get Read).
      2026-11-30: Studio Library on SharePoint parked ("don't worry about
      it for now"). Failed-publish cleanup on SharePoint: OPEN, solve as
      we work. Workflow now: Patrick publishes on the T7 only; Claude
      mirrors new publishes one way to SharePoint (never deletes there)
      and pulls colleagues' work back down on request.
- [ ] **SharePoint H phase** (2026-11-30, on hold until the T7 pipe is done): clean skeleton made at
      `Desktop\H_clean\NWF_SHF` (no assets; NWF's 75 shots in EAP_010,
      SEQ010, SEQ020: clean Maya shot projects in maya\, empty shot
      folders in every other software; 3,503 folders, 75 workspace.mel
      + pipeline.json with
      shotgrid_project_id null until the film is on dsc). Assets go over
      one publish at a time. Publish can't publish to an asset with no H
      folder yet (`list_h_assets`): decide pre-made folder per asset vs
      Publish creating it from ShotGrid. Check empty folders survive the
      browser upload.
- [x] **Publish builds on scratch, H only receives finished files**
      BUILT 2026-11-30: `publishTool_api.Staged` wraps the asset, shot
      (anim/layout + camera) and camera publishes; test
      `test_publishOnScratch_mayapy.py`. Left on H: remembered output
      formats, Studio Library backup (parked), renderSub resuming a broken
      copy. Scratch free-space check before a publish: not built yet.
      Hand test: publish a model, a rig, an env and an anim with caches on
      the T7; watch `<scratch>\_pipePublishing\` appear and vanish.
      Original note:
      (DECIDED 2026-11-30, user: "we don't want any work done on H drive.
      All work gets done on the scratch"). Today Publish exports straight
      to H (`publishTool_api.py:1661-1674`, caches/USD/FBX/keys/looks/
      contents in `publishTool_anim.py`, `publishTool_env.py`), edits the
      .ma on H (`drop_unknown_requires`), and deletes from H on failure.
      No recorded reason; it was just built that way. Change: build the
      whole publish in a temp folder in scratch's pipe-only
      `maya\publish\` area (never `scenes\<login>`), check it, then copy
      the finished files to H (add only) and lock them. Failure = delete
      the temp folder; H untouched. Also fixes the failed-publish item and
      fits SharePoint's add-only permissions. Next T7 task after the
      Build lists hand test. Why (user): working off H is "a massive slow
      down at RMIT", and students' scratch is small, so it can't hold a
      whole film. So: empty the temp folder right after the copy to H,
      check scratch free space before starting. No cleanup tool for
      Build's pulled copies (user: "There's no clean up gap the tools
      show the students what's published and what is not").
- [ ] Step 2: Lighting, FX, Creature publish items for a shot (spec §4o).
- [ ] Step 3: every file type for every department; nothing blocks making
      a reference live in a shot scene (spec §4o).
- [ ] Write `PIPE_DESIGN.md` (the living design doc for the Houdini
      teachers, `build_brief.md` folded in). Postponed from 2026-11-27.
- [ ] Hand test of §4n Build in Maya still pending (scout rig loaded
      instead of the cache on SEQ010_120: an old `lighting.json` on H,
      see §4o).
- [ ] Intermittent timeouts: `test_cameraExports`, `test_stageCache` pass
      alone, time out in the full run.

## Left 2026-11-03

Stage 2 started: tidy up and add features, with contributors joining. Read
`pipelineReview_stage2.md` (the review, plus your answers so far).

**GitHub: protect the repo before anyone joins**
- [ ] Review and merge the PR for branch `setup/contributors`:
      github.com/prSarell/scriptDev/pull/new/setup/contributors
      (CODEOWNERS, CONTRIBUTING, issue forms, PR check, `PIPE_RULES.md`,
      `run_tests.py`, `handTests.md`, the review). Tag `stage1` = the
      pipe before this, a permanent restore point.
- [ ] Settings → Rules → Rulesets: on `main`, require a PR with 1 approval
      and review from Code Owners; block force pushes and deletion; add
      yourself to the bypass list.
- [ ] Settings → Environments: create `student-release` with you as
      required reviewer. Move the 3 `SHOTGRID_*` secrets into it, then
      **delete the repository-level copies**.
- [ ] Settings → Collaborators: invite the contributors with the **Write**
      role (needs their GitHub usernames).
- [ ] Tell Claude who codes, who tests, and who does both, so it can make one
      issue per hand-test section for testers to pick up.

**ShotGrid: new site `dsc-sod-animation.shotgrid.autodesk.com`**
- [ ] Log in. Is anything already migrated, or is it empty?
- [ ] Ask Autodesk support whether they can migrate or clone the old site's
      (`nfw`) data. If not, Claude scripts it through the API: dry run first,
      then one project, keeping an old → new ID table.
- [x] DECIDED 2026-11-30: the new site is the whole school's site and
      replaces `nfw.shotgrid.autodesk.com`. Connected 2026-11-30 as script
      `rmitPipe` (key in `2027\prefs\shotSub_config_dsc.json`); site holds
      only Autodesk demo/template projects so far.
- [x] DECIDED 2026-11-30: NWF moves by matching its structure on the new
      site (created from H) and republishing everything through the pipe,
      so every stored ShotGrid ID is new-site native. No ID remap. The old
      site and the T7 stay as a read-only archive.
- [?] Republish version numbers: keep the current numbers (recommended,
      traceable to the T7 archive) or restart at v001?
- [ ] Make a restricted student script on the new site; only its key goes
      in the GitHub secrets (the release zip is public). `rmitPipe` is
      API Admin and stays on your machine only.
- [ ] Admin → Scripts: make a new script (e.g. `mpPipe`) with limited
      permissions, and a **new key** (the old key is inside the public
      mpToolSet zip). Put the key in your local `shotSub_config.json` and
      the GitHub `student-release` secrets. Never in chat or the repo.
- [ ] Then Claude updates `pipeline.json` (project ID) and the connection,
      checks names still match H, reruns `asset_tasks.py`, and you run
      hand tests S1–S4.
- [ ] shotSub link files (and probably Jiffy's) store the old project and
      shot IDs: relink by hand, or Claude writes a script to rewrite them
      from the ID table.

**SharePoint and server**
- [ ] When SharePoint is set up: send Claude the path to the synced H
      folder, then run `handTests.md` section K there, and again on the
      server.

**Hand tests**
- [ ] Work through `handTests.md` A–J on the T7 (report each result in a
      GitHub issue, or tell Claude the ID and what you saw).

**Claude to check**
- [ ] The first full run of `mayapy pipeDev/run_tests.py` was started
      2026-11-03 and hadn't finished when we stopped. Rerun it and look at
      the summary (`test_projectMatch_mayapy.py` is known stale).

**renderSub (built 2026-11-13, spec "renderSub")**
- [ ] Hand test the window in Maya (mpLighting shelf, after reinstalling
      mpPipe): render each frame mode, Cancel mid-render, close and reopen
      the window during a render, Play in RV, Delete, Publish. The engine
      was tested headless and on SEQ010_140 (published as
      `SEQ010_140_e131988_render_v001`, ShotGrid Version 13643); the
      window itself hasn't been clicked yet.
- [x] Hand test **partial publish** (built 2026-11-13 after a power cut; PASSED by the user 2026-11-13):
      reopen renderSub on SEQ010_160; `e131988_render_v003` should list as
      "39 of 181 frame(s) interrupted". Play in RV (1001-1039), then
      Publish Selected: H gets 1001-1039 (not the 1040 stub), ShotGrid
      note says partial. Also Cancel a batch render mid-frame and publish.
- [?] **Resume** a stopped render into the same version (render only the
      missing frames)? Not built; ask the user.
- [?] Add a **Lighting** task to the NWF shots (none have one), so render
      Versions sit on it. Claude can script it, as `asset_tasks.py` does for
      assets.
- [?] Arnold **batch** licences: this machine has none, so background
      renders carry Arnold's watermark. Do RMIT lab machines have them? If
      not, finals need a licensed machine, the farm, or an in-Maya render
      option.
- [ ] **Flow Render (Autodesk cloud rendering), researched 2026-11-13.**
      The user: "this might be a great option for students to handle test
      render submissions during animation without locking them out of
      machines." Planned as renderSub's **Render on: Flow Render (cloud)**
      (the greyed "Render farm" slot).
      - What it is: Arnold's cloud render service (tech preview since Arnold
        7.5.1, March 2026), not part of Flow Production Tracking. 40 h
        (2,400 min) free render time per user per month; CPU only; no
        end date or price announced; 7.5.4 added custom OCIO, UDIM tokens,
        a per-frame time limit. Sources: cgchannel.com Arnold 7.5.1 / 7.5.3
        / 7.5.4 articles; blogs.autodesk.com 2026-04-27 "Cloud Rendering
        with Autodesk Flow Render".
      - Scriptable (read on this machine, Maya 2027's Arnold):
        `C:\Program Files\Autodesk\Arnold\Maya2027\scripts\flow_render\`.
        `ExportQueueManager.instance().createNewJob()` then
        `flow_render.cmds.submitFlowRender.submitFlowRender(cameras, width,
        height, startFrame, endFrame, frameStep, ...` (CORRECTED 2026-11-13: `frameSampling` is
        motion-blur sub-frames, not a frame list; Flow renders start..end by
        step only), `
        autoDownload=True, autoDownloadLocation=<version folder>,
        jobId=job.job_id ...)`. Status: `cmds.flowRenderQuery(jobStatus=<id>)`
        -> (status, percent); local id -> cloud id with
        `flowRenderQuery(fgeIdFromJobId=...)` (see
        `cmds/waitForFlowRenderJob.py`). Plug-in: `flowRender.mll`.
      - How it uploads: saves a temp copy of the scene beside it, converts to
        USD in a background mayabatch (Maya stays free), uploads, renders in
        the cloud, downloads frames. Needs the scene saved.
      - Blockers: (1) needs Arnold for Maya 5.6.1+: in Maya 2027 here, NOT
        in Maya 2025's Arnold (the pipe's target); depends on RMIT lab
        versions. (2) Unknown if RMIT education logins get the free hours.
        (3) Preview: an extra option only, never a pipe dependency.
        (4) Untested: do Build's `$PIPE_SCRATCH` references and Alembic
        caches survive the USD export + upload? Does the export need an
        Arnold batch licence (probably not)?
      - [x] **BUILT 2026-11-13 as a trial** (user: "lets get it running so I
        can test it. If it turns out to be to difficult to manage we will
        ditch it."): `lightingDev/renderSub_flow.py` (all Flow calls; ditch =
        delete it + the Render on menu item), test
        `test_renderSubFlow_mayapy.py` (cloud stood in). Render on > Flow
        Render (cloud); greyed with the reason where Flow isn't in the Maya.
        Flow renders ranges only: Lighting check -> 5 evenly spaced frames
        (can be a frame off the end), Every Nth drops renderSub's added end
        frame, frame lists refused unless evenly spaced. (Tracking and
        download below SUPERSEDED 2026-11-18: see "simpler Flow flow".) Downloads go to
        `<version>\flow_download\` and are renamed into the version; leftovers
        (AOVs, anything unexpected) stay there, listed in render.json
        `flow.unused_downloads`. The cloud id is saved in render.json, so the
        window picks the job up after Maya restarts. Cancel after upload
        can't stop the cloud job (no API): it opens Flow's Job Monitor.
      - [ ] **User hand test:** Maya 2027, reinstall mpPipe, SEQ010_160,
        renderSub > Render on: Flow Render (cloud) > Lighting check at 25% >
        Render. Report: quota line (education hours?), upload/queued/running
        status, frames back in the version folder and correct (references,
        caches, textures), what's left in `flow_download\`, close Maya
        mid-render and reopen renderSub (does it pick it up and download?).
        Unverified until then: `flowRenderSubmit -download` behaviour and
        Flow's download folder layout.
- [ ] **Flow Render first real job, 2026-11-13** (end of day): SEQ010_160
      `e131988_render_v004`, whole shot 1001-1181. Scene export to USD done
      (~16 min, 553 MB); upload was in progress, no cloud id in render.json
      yet; quota 0 of 2400 min used, resets 2026-12-01. Next session: check
      v004 (queued/running/downloaded?), frames correct, minutes used per
      frame, what's left in `flow_download\`, and whether Maya was signed in
      with the RMIT education account. Log:
      `%TEMP%\setUP_v009_defaultRenderLayer_17388__1.log`.
      Seen in the export log: sky dome `light_shader.outputs:color` type
      mismatch (may light wrong); background export ran with
      `-proj ...assets\prop\backpack\` (wrong project: set the shot's
      project before submitting).
- [ ] **v004 cloud job FAILED (found 2026-11-13 17:00).** From
      `%LOCALAPPDATA%\Autodesk\Logs\FlowRenderMaya.log`: upload ok (one
      `403 Forbidden` at 16:12, retried with renewed URLs: likely the
      "lost connection" popup the user saw), cloud job
      `39e6ac5b-170f-49c7-bcfa-56ba23e6bbbf` (181 tasks) started 16:14:04,
      failed 16:15:50: "Task failed: Rendering failed, see log for more
      information". 0 min of quota used. `flowRenderSubmit -download` on it
      ran but found 0 outputs (no log comes down). Next: user opens Arnold >
      Flow Render > Job Monitor, clicks the failed job, reads a task log.
      Suspects: assets on D:\ / `$PIPE_SCRATCH` not uploaded (caches,
      textures), wrong `-proj` (backpack asset), sky dome type mismatch.
      Retry with a 1-frame, 25% test.
- [ ] **renderSub bug: cloud id never found.** `flowRenderQuery
      -fgeIdFromJobId` wants the plug-in's own submission id (log: "Job
      85d1ed75... submission finished"), not ExportQueueManager's job_id
      (207964c2...), so v004 sat at "uploading". Fix: get the id another way
      (try `flowRenderQuery -sceneActiveJobList`, or the submission
      callback) and test against a real job. Also check why ID_WAIT (300 s)
      didn't fail it. Leftover: `scenes\anim\e131988\setUP_v009__17388__1.mb`
      (394 MB) Flow didn't delete.
- [ ] **Flow hand tests 2026-11-18: cloud renders WORK; only renderSub's
      tracking is broken.** SEQ010_130 v002 (11 fr) and SEQ010_120 v001
      (101 fr, 1920x1080) both SUCCEEDED in the cloud, but renderSub marked
      them failed (no cloud id, even after ID_WAIT was raised to 30 min).
      `%LOCALAPPDATA%\Autodesk\Logs\FlowRenderMaya.log` shows the facts:
      - Flow AUTO-DOWNLOADS even with `job.autoDownload = False` (Arnold
        only passes the flag when True; the plug-in default is on) into
        `<shot project>\flow_render_images\<aov>\<prefix>.####.exr`, e.g.
        `beauty\SEQ010_120_e131988_render_v001.1001.exr`: renderSub's own
        names (its prefix is in the uploaded copy), AOVs in subfolders.
      - Speed: Maya's download ~4 MB/s (12 GB in ~50 min); the Job
        Monitor's zip download ~0.2-0.5 MB/s (unusable for full shots).
      - Size: 5 files a frame (beauty + denoise_albedo_noice, N_noice,
        variance, Z_noice), ~24 MB each: the noice AOVs are 80% of it.
      - CORRECTED 2026-11-18 (I first blamed Maya closing): the
        `pathmap.json` "Missing path mapping file" failure is Flow's
        **10-minute upload-link expiry**. SEQ010_120 v002 (101 fr): the
        354 MB USD took 12 min at ~0.5 MB/s, pathmap.json (uploaded last)
        got 403, Flow's retry wrongly said "already uploaded" and submitted
        without it. A Flow plug-in bug (it should renew the link): report
        to Autodesk. Workaround: keep uploads under ~250 MB (fewer frames;
        the USD grows with animated frames) or a faster connection.
      - [x] **BUILT 2026-11-18, the simpler Flow flow** (user: "Maybe all
        renderSub needs to do is send the render to the cloud"):
        `job.autoDownload = True`, `autoDownloadLocation` = the version
        folder; no cloud id, no status polling, no own download. States:
        uploading (until Arnold's queue lets the job go) -> "in the cloud"
        (waits for every beauty frame, untouched 15 s). `catch_up()` finishes
        a Flow version whenever its frames turn up later (Maya closed,
        Cancel, a Job Monitor zip saved into the version folder: unzipped,
        zip removed; frames in `<project>\flow_render_images\`: moved in).
        Warns when the export USD is over 250 MB. `api.cloud_job_id` ->
        `api.in_cloud`. Test 26/26. Old records with an `fge` id settle as
        interrupted, then catch_up picks their frames up.
      - [ ] **User hand test** of the above: a ~10-frame Flow render; frames
        should land straight in `<version>\beauty\` etc. and the version
        finish by itself. Check Flow honours `autoDownloadLocation` (if it
        still uses `flow_render_images\`, catch_up moves them anyway).
      - [?] Not done: a cloud job that fails in the cloud just never sends
        frames (renderSub can't see it; the status line points at the Job
        Monitor). A waiting cloud job blocks the next render until Cancel.
        Consider dropping the noice AOVs on cloud tests (1/5 the download).
- [?] Flow follow-ups offered, not yet agreed: delete Flow's temp .mb/.usd
      (~1 GB) when a cloud render is interrupted before upload; warn on Maya
      quit while a cloud job is still uploading; set the shot's project
      before submit. Also still open: Resume a stopped local render.
- [x] **BUILT 2026-11-19, render queue** (spec "Render queue"): renders from
      any shot at once (`api.RenderQueue`, the window's Render Queue list +
      Cancel Selected); batch renders one at a time, cloud uploads queued
      by Arnold; every Render saves the scene as its next version
      (`..._002.ma`) and renders a copy in the version folder, published to
      H and named in the ShotGrid note; Maya closing stops batch renders
      (and uploads still going) and the next Maya warns in the Script Editor
      (`renderSub_jobs.json` in Maya prefs, via `pipeEnv.install`); cloud
      renders sent before closing are watched again from any shot. Tests
      105/105 + Flow 27/27; the window itself not tested headless.
- [ ] **User hand test of the queue:** Flow render shot A; once it's in the
      cloud, open shot B, batch render it, then batch render shot C (waits).
      Check the Render Queue list, the scene versions (`_002.ma`...), C
      starting after B, A's Watch before publishing window coming up in
      another shot and publishing to A. Then close Maya mid-batch and check
      the Script Editor warning on the next start.
- [ ] Delete the test render when done with it: ShotGrid Version 13643 and
      `G:\H\NWF_SHF\...\SEQ010_140\images\lighting\e131988\e131988_render_v001`
      (watermarked, every 30th frame at 25%).

---

## 0. [x] How wip moves between machines — CLOSED 2026-10-23

Decided: unpublished work is the students' job; the pipe doesn't manage it.
To move work between machines, students make an iterative publish (not
blocked by approval) and Build it on the next machine. No wip texture
repointing, no "save my wip to H" action. Recorded in spec §3h (Build
section, "Wip between machines: CLOSED").

## 1. Hand tests in Maya (nothing here has been tried by hand yet)

Everything below passes its mayapy tests, but none of it has been tried by
hand. One T7 session could cover most of it.

- [ ] **Scene vs project** (spec §4e, 2026-10-28): open a SEQ010_140 scene,
      Set Project to the shed. Check that you're offered Open / New Scene /
      Keep. Pick Keep, then check that Build and Publish show the red banner
      and ask before acting, and that "Set Project to the scene's" clears it.
      Is the banner readable on the dark theme?
- [ ] **Shot working folders** (spec §4 "Shot working folders",
      2026-10-28): h_sync applied on the T7 2026-10-28 (363 working +
      3648 Studio Library folders; first apply since 2026-10-21). Set
      Project on SEQ010_140 and
      check your `scenes\lighting\e131988\` etc. Publish Animation with
      ABC ticked and check the caches land in `cache\alembic\anim\e131988\`.
- [ ] **Asset department Tasks** (spec "Publish thumbnail borders"): run
      `python desktopDev/asset_tasks.py --project 157 --apply` (61 Tasks,
      dry run checked 2026-10-28). Until then asset publishes stay
      iterative (blue) with a "no task" warning.
- [ ] **Thumbnail borders** (spec "Publish thumbnail borders"): publish
      iterative and check the Version and Shot thumbnails are dark blue;
      approve it, publish again, check green. Does ShotGrid's own thumbnail
      from the movie ever replace ours (thumbnail goes up after the movie)?
- [?] **Build by department** (spec §4 "Build by department", DRAFT): the
      department table is drafted. Decided 2026-10-28: asset scenes get
      turntable or witness cameras (never a shot's); a light rig publish
      from Animation, Layout or FX. Leaning: textures travel in a LookDev
      shader publish (like the rig's), no Substance Painter tool. Decided:
      Animation gets caches (to compare), FX gets no rigs; witness camera =
      a review camera made in the shot (§4d); light rigs publish under the
      shot's `scenes\lighting\`; model textures come from the model's
      shaders (optional). Decided 2026-10-30: light rigs publish to
      `scenes\lighting\<login>\`; other shot publishes stay put.
- [ ] **Build: Add to list / Build into** (built 2026-10-28): Set Project
      SEQ010_140, open an anim scene (`scenes\anim\e131988\`). Build into
      should read NWF_SHF | Shot | Animation | SEQ010 | SEQ010_140; Add to
      list offers Modeling / Rigging / Environment. Pick another shot in
      Build into: its list loads, the red banner says Build won't run, the
      Maya project doesn't move, Build Shot refuses; the banner button
      goes back. Open a scene saved in another shot: refused too, with
      Set Project to the scene's. Set Project to another shot with the
      Project Tool: Build into follows. Open a rig scene: Asset | Rigging,
      the same Build button. Keys from: pick another shot, its keys listed.
- [ ] **Animation caches are ticks** (spec §4k, built 2026-11-24): in a
      shot, add your animated items for Animation, tick **ABC** and **USD**
      on the row ("Publishes as" should end "+ ABC + USD cache"), publish.
      Check the thumbnail is green in ShotGrid, and the caches are in
      `cache\alembic\anim\<login>\` and `cache\usd\anim\<login>\`. Open a
      USD cache in Gaffer or as a Maya stage: does it play, with shaders?
      Then publish with no ticks: blue, no caches.
- [ ] **Shaders on caches** (built 2026-10-28, spec "Shaders on caches"):
      republish Scout's rig (it gets `_look.ma` / `_look.json` beside it)
      and a textured model; check the look files open with only shaders
      in them. Rebuild the rig into SEQ010_140, publish Animation with
      ABC ticked (§4k), then in an Animation scene tick Scout's cache
      row (it's in the list by itself), Build: the cache sits in `scoutrig_cache_GRP` (Reference display)
      beside the rig, wearing the rig's shaders and textures. Does Scout's
      MetaHuman face come through? Does the Reference display suit
      comparing, or should it be selectable / templated?
- [ ] **Lighting build** (spec §4 "Shot working folders"): Build a shot
      for rendering: newest Final caches, camera, full environment. Comes
      with Build by department; needs the open LookDev / lights decisions.
- [ ] Publish and Build windows on the T7 (backlog from 2026-10-15).
- [ ] Shot publish v0 with a real Approved Version on EAP_010_010
      (Layout / Blocking / Final tasks), backpack v008+ with the stamp.
- [ ] Rig hardlinks: build Scout into two shots, update one, choose
      "Every shot" / "Only this shot", reopen both (spec §4a).
- [ ] Keys column (built 2026-10-23, spec §4 item 7): publish Animation on
      one machine/drive, then in a fresh scene on another drive add Scout's
      rig and Build: keys on, same frames. Roll back to a layout publish;
      point the picker at another shot and take its keys; reopen.
- [x] **New machine: the Build list starts empty.** Fixed 2026-10-23: each
      shot's list is saved on H (`build_list.json` in the shot folder) on
      Build Shot and on "-", one list per shot, and fills Build on any drive
      (spec §4 item 7, "The shot's build list on H").
      2026-10-30: now **one list per shot per department**,
      `<shot>\data\build\<department>.json` on H; the old `build_list.json`
      is read as Layout/Animation's starting list, never written again.
- [ ] Hand test the department lists: Build SEQ010_140 as Animation, switch
      Build into to Layout (a different list), back to Animation (yours
      again); look in `G:\H\NWF_SHF\maya\sequences\SEQ010\SEQ010_140\data\build\`.
- [ ] **Output formats** (built 2026-10-30, spec "Students choose what a
      final publish makes"): publish a textured model with ABC, USD, FBX,
      OBJ ticked; check `<published name>_exports\` beside the `.ma`; open
      the FBX and USDZ in Blender/Unreal and check the textures show; publish
      the asset again and check the ticks came back. Next: the Unreal and
      Houdini presets (axis / scale), as settings.
- [ ] **Republish fieldA** (2026-10-30) with the new Publish: Asset →
      Modeling → environment → fieldA. Check H gets
      `fieldA_<login>_model_v001.ma` (not `_env_`) and Build in SEQ010_160
      lists it under Modeling. Its `_env_` publishes (and shed's) stay on H,
      not listed by Build.
- [ ] Stale test: `projectDev/test_projectMatch_mayapy.py` "Build: red
      banner shown" / "Build: asks first" fail (also on 2026-10-30's
      starting code): they expect Build to ask, but since 2026-10-28 Build
      refuses. Update the test to the refusal.
- [ ] **mpModel shelf, Convert to Model** (built 2026-10-30,
      `pipeDev/modelDev/modelTool_convert.py`, staff zip only): in an
      asset scene, Build the shed environment and a textured model (both
      referenced: Build into an asset references, like a shot, since
      2026-10-30); select each top node, Convert. Check: imported, no pipe
      group, no namespace, nothing moved or frozen, sky unlocked, `locators`
      gone, environment sets kept, textures copied into the asset's
      `sourceimages\<published name>\` and loading from there; save and
      republish. Also: reopen the asset scene on another drive and check
      Build's list for the asset comes back.
      Try it in a shot scene (refused) and with a `props_grp` already in the
      scene (refused). Open: should it work on rigs too (not now: models and
      environments only)?
- [ ] **One folder layout on scratch and H** (spec §4g, built 2026-11-23,
      `test_deptFolders_mayapy.py`). 2026-11-23: user test-published every
      published asset in SEQ010_160 -- "looks good". Still to check: Build
      lists old + new versions; an older shot's references; a model publish.
      Steps: reinstall the pipe, open SEQ010_160's
      `scenes\anim\e131988\setUP_v012.ma`, publish it as Animation. Check H
      gets `SEQ010_160\scenes\anim\e131988\SEQ010_160_e131988_anim_v002.ma`
      (v002: the old v001 is in `scenes\e131988\`, which isn't written to
      any more). Then a model or environment publish lands in
      `scenes\model\e131988\`. Build the shot and check it lists the old
      and new versions; open an older shot and check its references still
      load. Project Tool Update Scratch: other people's
      `scenes\<dept>\<login>\` come across (1:1, as decided).
- [ ] **Build loads published models as USD** (spec §4h, built 2026-11-23,
      `test_buildUsd_mayapy.py`): reinstall the pipe, open a copy of
      SEQ010_120's scene, Build, tick **USD** on grassB (v003) and Build.
      Answer Yes to switching: the grassB reference goes, `grassB_USD`
      appears where `grassB:geo` was. Check it draws, renders in Arnold,
      the scene file shrinks, and it reopens on another drive. Untick USD
      and Build to switch back. Then a new scene of the shot: grassB
      should start with USD ticked.
- [ ] **mpModel shelf, USD Hierarchy + USD Names** (built 2026-11-20;
      imported-model clean-up added 2026-11-23, `modelTool_usd.py`, test
      45/45 on 2025 + 2027, windows not yet driven in the GUI): import a
      bought/downloaded model with a namespace and junk in its names
      (`grassB_TypeGrassColor03_0610_GEO`). USD Names: pick its top group,
      Name to Field, cut it down to `_TypeGrassColor03_`, check the preview
      line, Remove; Strip Namespaces with the group picked, then with nothing
      picked (materials lose theirs too; a referenced model keeps its own).
      Ctrl+Z undoes each in one step. Then Build Hierarchy, Fix All, publish
      with USD ticked and open the `.usdz`.
- [ ] **shotSub / Jiffy shot data in the project's data folder** (built
      2026-10-30, for every student + the pipe): `<project>\scenes\<rel>` ->
      `<project>\data\shotgrid\<rel>` (shotSub + Jiffy SG link, publish log)
      and `<project>\data\jiffyShotData\<rel>` (JiffyPomo tasks, summary;
      Jiffy Schedule thumbnails in `data\jiffyShotData\thumbnails`). Show
      data (prompts, notes) stays in `~\jiffyData`. Old files are copied
      across on first read. Not yet in mpToolSet / studio4AnimToolset:
      resync shotSub.py, jiffyUtils.py, jiffySettingsTab.py,
      jiffySchedule.py when releasing (shotSub also carries the 2026-10-28
      burn-in change). Hand test: open a linked shot, publish in shotSub,
      check the link survived and `data\shotgrid\...` appeared; open
      JiffyPomo in a shot with old tasks.
- [ ] Hand test the shot list: build a shot on one drive, open a scene in
      that shot on another drive (T7 / D:), check the list comes back with
      the latest keys; "-" an asset, reopen, check it stays off.
- [ ] **Model textures** (2026-10-28): publish a textured model (a
      Painter export in sourceimages, UDIMs if you have them) and an
      untextured one. Check the textures land in
      `<asset>\sourceimages\e131988\<published name>\` on H, then Build the
      model into a shot on another drive and check they show.
- [x] Publish failure popup (2026-10-28): the red PUBLISH FAILED window
      checked by hand 2026-10-30 (RV not signed in).
- [ ] Publish popup additions (2026-10-30): with RV renamed or missing,
      publish and check you get the amber "PUBLISHED, BUT CHECK THIS" window
      for the movie warning. Unexpected (non-pipe) errors now end with
      "send it to your teacher"; you'll only see that when something
      genuinely breaks.
- [ ] Model/rig/lookDev folders (2026-10-28, spec "Asset working folders"):
      run h_sync on the T7 to add them to existing assets; Set Project an
      asset and check scenes\model|rig|lookDev\e131988 are made; Save Here a
      model scene; publish it and check it lands in scenes\e131988.
- [x] ~~Import into Asset (2026-10-28)~~: replaced 2026-10-30, Build into
      an asset references like a shot; Convert to Model makes it editable
      (see the mpModel item above).
- [?] MetaHuman model publish (2026-10-28): the plain model publish drags
      the original meshes in through the `*_pgcombined` face sets (Scout
      model v001 has the model twice) and those sets must be kept. Needs its
      own publish: how to detect it, what it keeps, where it goes next, name.
- [ ] **Send to Gaffer** (built 2026-11-24, spec §4j): in a shot scene saved
      in `scenes\lighting\<login>`, select a character, a light and the
      camera, press Gaffer on mpLighting. First time: locate the Arnold SDK
      (get 7.5.2.0 to match MtoA). Gaffer opens on the new `.gfr`; check the
      shaders, light and animation, and render. Change something in Maya,
      send again, Carry On: Gaffer isn't opened twice; press Reload on
      fromMaya. Start Again: a new `_v002.gfr`.
- [ ] **Gaffer bundle**: build mpPipe (with Gaffer), on another machine drag
      `gaffer\install.py` in: unzips to Documents\maya\gaffer, desktop
      shortcut works; `uninstall.py` removes it but leaves film files.
- [ ] **Gaffer renders in Scout** (OPEN, user 2026-11-24): a Gaffer
      dispatcher that hands renders to Scout's render service.
- [ ] Add `gaffer\` to h_sync's film structure (like `substancePainter\`).
- [ ] **Set Project Cancel** (built 2026-11-24, spec §4e): with a shot
      scene open, Set Project an asset and press Cancel on "Switch scene?".
      The Maya project, Studio Library and the scene stay as they were.
      Try Cancel on the unsaved-changes question too.
- [ ] **Publish versions up** (built 2026-11-24, spec renderSub "Publish
      does the same"): change your environment scene and press Publish. The
      question names the next file (e.g. `_004.ma`); Version Up and Publish
      saves it and you carry on in it. Publish again with no changes: no
      question, same file. Try Save Over once too.
- [ ] **MetaHuman face board not rendering** (built 2026-11-24, spec
      "Rig publish group + DNA"): republish Scout's rig, Build it into a
      shot and do a test render (renderSub). The face board shouldn't show;
      it should still show in the viewport and its sliders should still
      pick. The publish summary says how many meshes were set.
- [ ] Scout v004 in a shot: can animators click-select controls inside
      the dagContainer group? Try it once with
      `selectPref -containerCentricSelection` on as well (review #9).
- [ ] MetaHuman face after a **drive change**: open a Scout shot from a
      different drive letter and check the face moves. The DNA path is only
      fixed after the scene opens (review #5). If it fails, fix the path
      *before* open instead.
- [ ] Everything with a real **RMIT login** (not `scout`).
- [ ] **Picker row redesign** (2026-10-22), Publish and Build: Film |
      Asset or Shot | Department | Type or Sequence | Asset or Shot, then
      - / +, and ticks on the list. Used for the shed environment publish
      and build (2026-10-22). Still to check: Build follows a newly opened
      scene when the window is clicked, and a new scene builds into the
      Project Tool's shot.
- [ ] **Set Project** in the Project Tool (Build's button was removed
      2026-10-22; Build still sets it): File > Open starts in
      the new project, it shows in Recent Projects, and it's remembered next
      session (fixed 2026-10-21; the Maya-UI part can't run headless).
- [ ] Build tab: **Remove from List** and the new **Show:** department
      filter (2026-10-21).
- [ ] **Studio Library** (spec §4b): Set Project on a shot → two libraries
      appear ("NWF_SHF Show", "NWF_SHF <shot> (mine)"), the shot one opens
      by default, show-library poses are found 8 folders deep; a publish
      backs up; a wiped scratch comes back on Set Project.
- [ ] **Watch before publishing** (2026-10-21, simplified 2026-10-22): Publish
      opens the movie in RV as a reminder; Publish / Cancel work straight
      away, and closing RV brings that window to the front. Check it does
      come to the front over Maya, and that Cancel leaves nothing on H,
      ShotGrid or scratch.
- [x] **Environment publish** (spec §4c): DONE by hand 2026-10-22 —
      `shed` environment published from SEQ010_140 (`shed_scout_env_v001`,
      cache + sky image on H) and built back into a shot, with the new
      picker row and the `buildings` group. Still worth a look: does the
      sky image plane show its picture in the built shot (through
      `$PIPE_SCRATCH`)?
- [ ] **Unkeyed settings through a clean build** (spec §4 item 7,
      2026-10-28): reinstall the tools, republish SEQ010_140's animation
      (the old publish has no settings, and its AnimLayer1 arms were missed),
      then clean-build it. Scout's clavicles and FK arms should match the
      layered scene (baked, a key every frame). The character
      should be in camera with its master control unkeyed, and any space
      switches as they were. Also try a prop placed in the shot with no
      keys at all. Worth a look on a MetaHuman rig: how big the map gets
      and how long Build takes to set it.
- [ ] **One movie for camera + animation** (spec §4 item 1, 2026-10-28):
      tick the camera and a character for Animation and publish. You should
      get one review, one movie and one ShotGrid Version, with the
      Status line showing "vNNN (login), camera vNNN". On H: the camera's
      three files plus the anim files.
- [ ] **Scratch on a different drive** (spec §3i, 2026-10-22): copy a built
      shot's scratch film folder (shot + `maya\publish\`) to another drive
      letter, e.g. a USB stick as `E:\`. With the saved scratch setting
      still pointing at the old drive, open the shot from `E:\` and check:
      references, rig textures, MetaHuman DNA (rig logic runs) and the sky
      image plane all load from `E:\`; Build, Publish and the Project Tool
      each say "Scratch drive set to E:\". Then delete `E:\...\maya\publish\`
      and check Build/Repair pulls the shot's versions back from H.
- [x] **Unpublished textures on another drive**: CLOSED 2026-10-30. Left
      to the artist, like wip (item 0). Texturing happens off pipe
      (Substance, Photoshop). To publish textures, load them onto the model
      in Maya and publish from Maya; the publish finds them through the
      shaders and copies them to H. A missing texture already stops the
      publish and names the node.
- [ ] **Type and Item dropdowns, caches for Lighting** (spec §4l,
      2026-11-25): on SEQ010_040, publish Animation with ABC, USD and FBX
      ticked. Then in a Lighting scene on SEQ010_120, go to Add to list and
      pick Shot | Animation | SEQ010 | SEQ010_040. Check that Type offers
      Camera and Cache, and that Item shows `scout_ABC`, `scout_USD` and
      `scout_FBX`. Add and Build each one:
      - the ABC should come in as a reference wearing the LookDev look;
      - the USD should come in as a stage that plays and renders with its
        Arnold shaders;
      - the FBX should come in as a reference with its skeleton, posed
        correctly on the last frame.
      Also open the FBX in Unreal or Blender to check the skin and joints
      come through. And: is "every department builds everything" right
      once tested?
- [ ] **Shot props, USD stages, contents** (spec §4m, 2026-11-25): in
      SEQ010_120's anim scene, rename polySurface10 to walkingStick and
      the power pack's `group` to powerPack, then add them, scout and
      hillShed's USD stage to Publish and publish with ABC ticked. Check:
      the rows say "constrained" / "USD stage, model v002"; in a Lighting
      scene the stick and power pack follow scout's hand and wear their
      shaders; hillShed's ABC wears its model look; every cache sits under
      an RMIT pipe group; `..._anim_v###_contents.json` lists everything.
- [ ] **Camera to other software** (spec §4m, 2026-11-26): on a Camera
      row tick ABC, USD and FBX and publish (with or without Animation
      rows). Check `<shot>\cache\{alembic,usd,fbx}\<dept>\<login>\`
      has `<shot>_<login>_cam_v###` files, then open each where it's
      going: FBX in Unreal (Sequencer, import onto a CineCamera) and
      Blender, ABC in Houdini / Blender, USD in Gaffer / Unreal. The move,
      focal length and film back should match Maya's camera1 frame for
      frame. Check the scale too (Maya cm vs Unreal cm, Blender/Houdini m).
- [ ] **Lighting imports caches; looks** (spec §4m, 2026-11-26): republish
      the hillShed environment (first look) and scout's rig (boots in the
      look). In the SEQ010_120 Lighting scene, Build the caches again: the
      referenced ones are swapped for imports. Check: the meshes show under
      each `_cache_GRP` in the Outliner and can be selected; hillShed, its
      sky and scout's boots have their textures; the AlembicNodes read from
      D:\ (`$PIPE_SCRATCH`), not G:\H; the saved scene stays small.

## 2. Decisions waiting on you

- [?] **Rollback undone by the default button** (review #4). Shot A is
      rolled back with "Only this shot", then updating shot B offers
      "Every shot" as the default (Enter) and re-updates A. Either make
      "Only this shot" the default, or remember rolled-back shots in the
      manifest and leave them unticked.
- [x] **Whole-scene rig publish** (review #6): DECIDED + BUILT 2026-10-30.
      The rigger selects the rig's top group and adds it; only what's inside
      that group is published (its shaders and textures come with the meshes
      in it), and anything outside stays behind. Nothing selected or two top
      groups is refused (`check_rig_selection`), and so is Whole Scene on a
      Rigging row. Hand test: add a Rigging row with nothing selected (it should
      be refused), then with the rig's top group selected (published, with a
      stray light left out).
- [x] **Environment cache in shots** (spec §4c): CLOSED 2026-10-30. The
      one-frame `.abc` is only for export to other software (e.g. Unreal),
      never used in shots.
- [?] Follow-on: should Build stop copying that `.abc` into scratch
      (`SIDE_FILES` in `buildTool_api.py`), since shots never use it?
- [?] **MetaHuman model publish** and **rollback default**: to discuss
      later (2026-10-30).
- [?] **Four MetaHuman DNA defaults**: folder, refuse if missing, warn on
      mismatch, full copy per version. These were my suggestions and were
      never confirmed one by one.
- [?] **Shot publish "not in v0" list**: explained 2026-10-15 but never
      explicitly confirmed.
- [?] **What decides the latest shot publish**: still open, doesn't block
      v0.
- [?] **Shot publishes pile up on H** (raised 2026-11-23, don't rush it;
      decide before March 2027). Every Layout/Animation publish writes, flat
      into `scenes\<dept>\<login>\`: the full shot `.ma`, a keys `.ma` + map
      `.json` per animated asset, a map `.json` per static asset with
      settings, and the camera files. SEQ010_160 v002 = 9 files; ~30
      publishes = a few hundred files in one folder. Nothing cleans up.
      The per-asset files are needed: Build's Keys column puts one asset's
      keys back on that asset, from any version (spec §4 item 7, DECIDED
      2026-10-23). Options (any mix):
      - **A. One keys file per publish:** `<shot>_<login>_anim_v002_keys.ma`
        + `_keys.json` holding every asset, grouped per asset; Build imports
        only the picked asset's curves. ~5 files a publish, Keys column
        unchanged.
      - **B. Version folders:** `scenes\anim\e131988\v002\` holds everything
        from that publish; easy to browse, archive or clear old versions.
        Touches Build, textures path, rig reference paths (§4a), Studio
        Library backups.
      - **C. A clean-up rule** later (e.g. keep the latest N + any version a
        later stage uses), easier on top of B.
      Suggestion: A + B as one spec change and one build; old flat files
      still read (like §4g). Caches stay one `.abc` per asset (final only).
      To do when decided:
      - [ ] Pick A / B / C; write it into the spec (§4g / §4 item 7)
      - [ ] Build it + tests; Build reads old flat + new layout
      - [ ] Hand test: publish SEQ010_160, Build it, pick keys per asset
- [ ] **SEQ010_160 `anim_v002.ma` is 537 MB** (v001: 84 MB). It holds
      3,740 meshes saved straight into the scene, not referenced: 1,870
      `grassTuft`, 1,425 under `grassBRNfosterParent` (orphaned from the
      grassB reference; likely names inside grassB changed after the shot
      referenced it, e.g. Renumber; not confirmed) and 354 `tuft_`. It comes
      from the working scene `setUP_v012`; every publish of it copies the
      lot. Look into it before the pile-up decision above: size, not file
      count, is what fills H.
- [?] **A reference left in an environment scene** (2026-12-07). The
      fieldB environment publish failed with a bare "list index out of
      range". The lead's diagnosis: grass was referenced in to dress it,
      duplicated, and the reference left in the scene, so Publish tripped
      moving the referenced textures. They removed the reference and the
      publish then went through, which backs the diagnosis; no traceback
      was kept, so the exact line is unknown (the installed pipe was the
      3 Dec build). To do: rebuild it in a throwaway test (textured grass
      referenced into an environment, duplicated, reference kept) to find
      the line, then make Publish say what's wrong. The lead chose to
      **refuse** (2026-12-07: "we might need an error message eg 'you
      cannot published a referenced asset or texture'"). Still to decide
      (they asked to be reminded 2026-12-08), as Build brings published
      assets in as references: (1) blanket: Model and Environment publishes
      refuse anything from a reference, published or not (recommended), or
      (2) only references to files off pipe. Shot publishes untouched.

## 3. Bugs and risks found in the review

- [x] Build lost its "Nothing has been published" message (#1), fixed.
- [x] Shapes in `cache_SET` made shots cache the whole rig (#2), fixed.
- [x] A group and a mesh inside it in `cache_SET` broke the Alembic (#3),
      now refused at rig publish.
- [x] **Namespace clash on publish** (#7): FIXED 2026-10-30. Stripping
      namespaces could make Maya silently rename a node (`head_rl4` →
      `head_rl5`). Publish now refuses before ShotGrid or the playblast,
      lists each clash, and leaves the scene as it was
      (`check_namespace_clashes`, `test_namespaceClash_mayapy.py`).
- [x] **MetaHuman face controls in a selection publish** (#8): FIXED
      2026-10-30. If `headGui_grp` isn't inside the published group, the
      Rigging row is refused (when added and at Publish) and the message
      names `headGui_grp`, instead of `face_controls_SET` coming out short.
- [ ] **macOS** (#10): the T7 is NTFS, which a Mac can only read, so the
      desktop tool can't write to the stand-in H from a Mac. On macOS,
      Build's "latest" uses modified time, so a copied publish can sort
      wrong; use the creation time (`st_birthtime`) there.
- [ ] Minor: the artist's name is looked up in ShotGrid twice per publish;
      the plug-ins stamp lists every plug-in in the scene, not just the
      selection's; each relink re-locks the whole `publish\` folder (slow
      as textures pile up).

## 4. Environments (spec §4c, built 2026-10-21)

- [ ] Get `D:\NWF_SHF\maya\sequences\SEQ010\SEQ010_140\scenes\environment_001.ma`
      ready to publish:
  - `shed` sits at 0,0,0 with its pieces placed. That's fine now: its
    locator goes at the bottom-centre of the pieces, turned -9.7° like them
    (checked on a copy). Check that's where you'd want a 0,0,0-modelled
    shed to snap to.
  - Add the sets: `environment_SET` holding `landscape_SET` (ground),
    `building_SET` (shed) and `sky_SET` (imagePlanesky).
  - Move the sky image from `D:\projects\nwf_PREVIS\sourceimages\` into
    the environment asset's own `sourceimages\`. Publish only warns about
    it and copies the image anyway.
- [ ] **Tools to build and name the sets** (and groups) for students.
- [ ] More sets later: **props, vegetation, water, junk**. Water may need a
      full-range cache; vegetation shouldn't be frozen; junk is placed
      like buildings.
- [ ] **Lookdev re-linking**: Alembic carries neither sets nor shader
      assignments, so lookdev must be re-linked to cached meshes by name
      or by a per-mesh tag attribute (e.g. `pipe_look`) that Alembic does
      carry.
- [x] ~~Confirm the **house-on-locator** workflow~~: dropped 2026-11-12.
      Publish no longer makes `_LOC` locators (spec §4c, 2026-11-12); an
      artist who wants one adds their own, and it publishes as is.
- [ ] Hand test in Maya: an environment with several groups (and groups
      inside groups) in `building_SET` publishes, and an older publish
      with a `locators` group still converts cleanly (Model).
- [x] Hand test in Maya: fieldA `set_002` (grass imported twice) hits a
      namespace clash, **Fix Namespace Clashes** clears it, and the
      environment publishes (spec 2026-11-12, namespaces). Done 2026-11-12.
- [ ] Hand test in Maya: Build > Add to list > **Shot** > Layout >
      SEQ010 > SEQ010_160 > + > Build into the fieldA environment. The
      camera arrives as `camera1` in `SEQ010_160_cam_GRP`, timeline set to
      the shot's range, the viewport shortcut finds it. Then commit
      (uncommitted 2026-11-12): Build work on a `pipe/` branch from `main`;
      `PIPE_RULES.md` item 2 + `run_tests.py` (skips userSetup) on
      `setup/contributors`.

## 5. Studio Library (spec §4b, built 2026-10-21)

- [ ] **Deleting a pose for good** is a staff job on H: a pose deleted on
      scratch comes back on the next Set Project, because the sync only adds.
- [ ] After switching project, Studio Library must be **reopened** if it
      was open.
- [ ] **Time the restore at RMIT**: it walks the H show library on every
      Set Project (fine for NWF's ~3,600 folders locally).
- [ ] **Load test with a class**: Studio Library's own index
      (`.studiolibrary\database.json`) in the shared show library is
      written by everyone at once; it rebuilds itself, but check it holds up.
- [ ] Run the desktop tool for real on the T7 to create NWF's show library
      folders (6 characters × 75 shots).

## 6. Open threads (not started)

- [ ] **Before the move to Maya 2027** (checked 2026-10-28, 2027 installed
      on this machine; pipe tests all pass under it):
      - Studio Library 2.20.2 won't import in 2027 (bundled `six` 1.12 vs
        Python 3.13). Update it in both toolsets (newer release, or a
        current `six`).
      - 2027 builds needed: mGear (Scout's rig; `mGear.mod` stops at 2026),
        MetaHuman for Maya (v1.2.50 lists 2023-2026), ngSkinTools2,
        DuBlast, MetaHumanExtraTools, Fab bridge.
      - Students rerun the installers in 2027 (shelves/prefs are per
        version; scripts are shared, so tools must keep working in both).
      - Decide: switch everyone at once, or allow a mixed year (Build now
        warns on files from a newer Maya).
      - If docked windows misbehave: Autodesk known issue MAYA-142238
        (Qt AA_DontCreateNativeWidgetSiblings in userSetup.py).

- [?] **PARKED 2026-10-26: things made in the shot + reusing them in
      another shot** (spec §4d). Your idea of a shot group with
      rig / model / lights / reference / cache / fx groups and sets, a
      custom one-shot rig, and publishing animation to another shot.
      Open questions are listed in §4d; come back to it later.

- [ ] **Build warning** when a rig's `pipe_plugins` aren't loaded. When
      building it, make the stamp list only the plug-ins used inside the
      selected rig group. Today it lists the whole scene's, so a stray
      Arnold light would give a false "needs mtoa" warning. Nothing reads
      the stamp until then, and it never affects Unreal or Houdini
      (2026-10-30).
- [ ] Scan a newer **Advanced Skeleton** rig and a **Rapid Rig** rig for
      their set names (`rig_rules.py`).
- [ ] **Rig version record on H**: the scratch manifest gets wiped, and with
      fixed rig names a wipe silently resets every shot to the latest rig
      and loses rollbacks. Also a "restore my scratch" action (spec §4a).
- [ ] **The edit**: EDL + project file to H via the desktop tool (parked,
      spec §4a).
- [ ] **Class Project Setup Tool** (desktop, Windows and macOS) beyond
      `h_sync.py`.
- [ ] **Jiffy Schedule** integration with the pipe / Project Tool.
- [ ] Offered earlier, not done: a self-unload line in every
      `install.py`/`uninstall.py` (Maya caches a dropped `install` module),
      and the repo mpPipe installer running from source.

## 7. Housekeeping

- [x] **Commit today's work**: committed locally 2026-10-21 (`8c02061`),
      not pushed.
- [x] **Pipeline tools backed up to git**: the user is fine with the public
      scriptDev repo (2026-10-21); everything pushed (`e74fb3f`). Pushes of
      `pipeDev/` never trigger a student release; only changes under
      `mpToolSet/` or `studio4AnimToolset/` do, so check those before pushing.
- [ ] **Rebuild the staff zip** (`mayapy pipeDev/pipelineInstaller/build_zip.py`)
      once you want to test on the T7; it now includes `pipeStudioLibrary.py`
      and `publishTool_env.py`.
- [ ] **Evidence for IT**: class-sized load, pull/publish timings, the
      permissions needed (shared server case).
- [ ] This machine's mayapy prints a traceback from
      `FabPlugins\...\userSetup.py` ("initialize_plugin is not defined") on
      every start. It's harmless for the tests, but worth fixing or removing.
