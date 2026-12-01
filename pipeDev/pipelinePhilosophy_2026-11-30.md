# Pipeline philosophy: linear plumbing, non-linear filmmaking

A conversation between the project lead and Claude, 2026-11-30, recorded
verbatim (typos kept) for later use in course material. It came out of the
Build tool discussion (spec §4o, lists per production stage), where Claude's
proposal had treated the pipeline's stages too literally as a fixed sequence.

---

**Project lead:**

> ok we were last working on the build tool and running into some issues where we were misunderstanding each other. I think that this could be resolved if I were to explain the work flow a little more clearly. There are two concepts in the pipe workflow that clash, but the pipe needs to be able to deal with. On one hand it is a linear process, in that you start marking assets, those assets go into a shot, get animated or simulated, are then cached light and rendered before moving to comp. Does that make sense?

**Claude:**

> Yes, that makes sense. That's the linear side, the order work flows through the pipe:
>
> **make assets → put them in a shot (layout) → animate or simulate → cache → light → render → comp**
>
> Each step hands its output to the next. Animation works on what layout placed, lighting works on the caches animation and FX made, and comp works on the renders. In pipe terms, each stage's publish is what the next stage builds from.
>
> I'm guessing the other concept is the one you raised on the 27th: in practice none of those stages is ever finished before the next one starts. Is that right? Go ahead with the second half.

**Project lead:**

> Things to move through the pipe in a linear way, but as a movie gets made and more things get created data builds up about the movie as it grows and the people making the move discover things about the movie that they didn't know when the first started making it. This new information changes how we think about the story and the design, even the look of a character might need to change in order to better support the story. I like to think of it like this: the goal is not perfection, the goal is authenticity. So the pipeline facilitates progression of the project and it needs to be linear to do that, but good film making happens in a non linear way at all stages of production.

**Claude:**

> That makes sense, and I think I can see where we were talking past each other.
>
> **What I'm hearing:**
> - **The pipe is linear in its plumbing.** Data has a direction: assets into shots, shots into caches, caches into lighting, renders into comp. That direction is what lets the film progress.
> - **The filmmaking isn't linear.** A discovery can happen at any stage and change something at any other stage. Lighting might show that a character's look doesn't support the story, so the model or LookDev changes mid-production and the change has to flow forward again through shots already in progress. Animation might find that a shot needs a prop that doesn't exist yet.
> - **So the pipe's job isn't to enforce an order.** It carries changes through in that direction from wherever they start, as often as they happen, without anyone having to rebuild from scratch. "Authenticity, not perfection" means the pipe should never punish someone for changing their mind late.
>
> **Where I think my proposal went wrong:** I treated the order of the stages as a sequence of handoffs. Animation starts from Layout's publish, Lighting starts from Animation's, and so on. That assumes each stage happens once, in order, and finishes. In your model the stages are always all live: everyone is working at once, each publish is a new piece of information, and anyone downstream should be able to pick it up whenever it's relevant.
>
> **What that might mean for Build:**
> - A shot's list is less a fixed recipe and more a view of the newest information. Here's what's published for this shot right now, and here's what changed since you last built.
> - Direction still matters. Lighting naturally wants caches, and Animation wants rigs. But that's about what each stage typically reaches for, not a gate.
> - A change upstream, like a new character look, should reach every shot downstream without anyone re-adding it by hand. §4m already does this for looks on caches, and the same idea may need to apply more widely.
>
> Before I go further: does that match what you mean? Is there a specific case from Friday's test, the scout rig turning up in Lighting instead of the cache, that you'd frame differently with this in mind?

**Project lead:**

> Yes that is a better understanding, you're not wrong that a pipeline is a sequence of handoffs, but you just interpreted it too litterally. Can you document this conversation verbatum please - I would like to refer back to it for course materail later.

---

## Part 2: departments, build lists and publishes

The conversation went on the same morning, turning the idea into decisions
for the Build tool (recorded in spec §4o, "DECIDED 2026-11-30"). Verbatim
again; Claude's file and tool work in between is left out.

**Claude:**

> I've written the conversation up word for word in `pipeDev/pipelinePhilosophy_2026-11-30.md`. Your wording, typos included, is untouched. It starts from "ok we were last working on the build tool…" and runs through your last message. A short note at the top says it came out of the §4o Build discussion. I left out this morning's status check and the git question, since they aren't course material. I've committed and pushed it to `pipe/build-shot-item-menus` (`27e7608`). It's under `pipeDev/`, so it won't trigger a student release.
>
> I've also saved the idea to memory, so future sessions keep it in mind: the pipe's handoffs have a direction, but every stage stays live. It should also become a core section of `PIPE_DESIGN.md` when we write it.
>
> When you're ready, we can go back to §4o and the per-stage lists with this in mind.

**Project lead:**

> apologies for my bad spelling.

**Claude:**

> No need to apologise, it was all perfectly clear. I kept the typos in the record only because you asked for it verbatim. If you'd like a version with the spelling fixed for course handouts, I can do that and leave the wording exactly as it is.

**Project lead:**

> thanks - so with this conversation in mind can we set our minds to getting a working version of the build tool operational.

**Claude:**

> I've been through the Build code and what's on H for SEQ010_120 to see what we have to work with.
>
> **What's already there:**
> - Every Layout and Animation publish already writes a `_contents.json` next to it. It lists everything in the scene: which assets, which versions, whether they were loaded as a rig reference, an import or a USD stage, and which caches that publish made. SEQ010_120 has these up to `anim_v008`.
> - Build doesn't read them yet. It still reads the shared `build_list.json`, and SEQ010_120's copy still holds `character/scout/rig`. That's where Friday's stray rig came from.
>
> **A proposal, with "linear plumbing, non-linear filmmaking" in mind:**
>
> 1. **The list starts from the newest published information, not a saved list.** When you open Build in a shot scene, the list fills from the newest publishes for that shot.
>    - Your own stage's newest publish, if there is one, because it describes where the shot is now.
>    - Otherwise the stages that feed yours: Lighting gets the newest Animation, Creature and FX publishes, and Animation gets Layout's. This is only where the list starts, never a gate.
> 2. **Downstream gets what upstream published, not what it used.** Animation used the scout *rig* and published a scout *cache*. Lighting's list therefore offers the cache, which is exactly what went wrong on Friday. Cameras and environments come through as they are.
> 3. **Newer information is offered, never forced.** If Animation publishes v009 after you built, Build shows it ("Animation v009 since you built"). You tick it when it's relevant to you, so changes from anywhere can flow forward at any time.
> 4. **The scene is your record.** Whatever you've built and saved is yours, and + / − / Load list stay free in every direction. Build stops writing lists to H, so H goes back to holding only publishes. The old `build_list.json` and `<dept>.json` files are left alone and no longer read.
> 5. **The Type filter** on Add to list: Cache offers only caches, Camera only cameras, Rig only rigs.
>
> Two questions before I build:
> - **Does point 1 sit right now?** My guess is that Friday's "not quite" was about the order being read as a sequence of gates. Here the order is only a default.
> - **Point 4:** is it OK to stop writing the shared list to H? You liked it on the 27th as a backup students can't delete. Under this design the publishes do that job, but I don't want to undo a decision you made without asking.

**Project lead:**

> we were having trouble pinning down how the pipe knows which 'build list' is associated with which publishes, and we also established the idea that we need seprate build list for what is published by each department. So this means a lighting build list is determind by the artist selecting lighting as the deparmtent for the build to be published under. Or animation - which is would trigger the cache process. We can also see that different departments publish different types of things, and import things via the build tool in different ways. Animation needs referenced files, mostly other deparments dont.

**Claude:**

> That clears up the piece we couldn't pin down. Here's how I now understand it:
>
> **How a build list connects to publishes**
> - The link is the **department the artist picks when they publish**. A Lighting publish defines the Lighting build list. An Animation publish defines the Animation build list, and because it's Animation, it also makes the caches.
> - Each department has its own list, and **that department's newest publish is its list**. Each publish already records its contents in `_contents.json`, so no separate list file needs to be written.
> - Build knows which list to show from the department of the scene that's open. Since §4g, the folder tells it: a scene in `scenes\lighting\<login>\` gets the Lighting list, and one in `scenes\anim\<login>\` gets the Animation list.
>
> **Departments publish different things and build them differently**
> - **Animation** needs live, editable assets. Rigs, environments and props come in as **references**, and Animation publishes keys and caches.
> - **Most other departments** work on results rather than on rigs. Caches, cameras and environments are mostly **imported** (or loaded as USD), and each department publishes its own output: Lighting publishes light rigs and renders, and FX publishes sims.
>
> So the same item can come into the pipe in two forms. Scout is a referenced rig in Animation and an imported cache in Lighting. The department decides which form it gets.
>
> **To pin down before I build**
>
> 1. **The first time.** Before Lighting has ever published on a shot, its list is empty. Should Build then offer the newest publishes from the departments that feed Lighting (Animation, Creature, FX) for the artist to tick? Or should it start empty, so the artist uses Add to list and Load list?
> 2. **The load mode for each department.** I'd like to write this table down as the rule. Can you correct it?
>
> | Department | Rigs | Caches | Environments / models | Camera |
> |---|---|---|---|---|
> | Layout | reference | — | reference or USD | build |
> | Animation | reference | import (to compare) | reference or USD | build |
> | Creature | reference? | import | reference or USD | build |
> | FX | — | import | import or USD? | build |
> | Lighting | — | import | USD or import? | build |
>
> The question marks are the cells I'm least sure of. Creature (cloth and hair) might need the rig, or only the animation cache. I'm also unsure whether FX and Lighting should import environments or only load them as USD.

**Project lead:**

> 1. No if notion has been published by lighting nothing should be listed as from lighting in the build list. If anther assets exists and is published by another department, the artist would need to select that deparment to build from. 2 All correct for rigs, except I am unsure about creatures they may need both - as long as the pipe does not prevent any department from importing a referenced rig to make it live this works. Caches Layout may need to import caches lets not lock them out. I have a question for environments / models will mostly be build the models that get prublished as USD FBX OBJ MAYA files etc. They may need to import assets from other departments or projects as references or live - again as long as the departments can import a referenced asset I think we ar eall good. I am unsure what you mean by build for camera?

**Claude:**

> **What "build" means for the camera:** Build brings in the shot's published camera the same way in every department. It imports it as `camera1` inside `<shot>_cam_GRP`, driven by `camera1_DATA` and locked so nobody bumps it, and sets the timeline to the shot's frame range. "Build" in the table just meant "Build's usual camera handling." The camera is imported, not referenced.
>
> That leads to a question: **should the camera stay locked in every department?** Layout makes the camera, so Layout probably needs it unlocked. Should Animation, Lighting and the others get it locked?
>
> **What we've now decided:**
>
> 1. **A department's list only ever holds what that department published.** If Lighting hasn't published on a shot, the Lighting list is empty. To use something another department published, the artist picks that department in Add to list. There are no upstream defaults and no guessing.
> 2. **Each department gets a default load mode, and nothing is locked out:**
>    - Rigs are referenced by default. Creature may need both a rig and a cache.
>    - Any department, Layout included, can bring in caches.
>    - Models and environments are built from whatever their publish wrote (Maya, USD, FBX, OBJ), and any department can bring in assets from other departments or projects.
>    - **Any department can turn a referenced asset into a live one.** That's the rule that makes the rest work.
>
> **One thing I need to check against rule 2:** two existing pieces of the pipe may block making a reference live.
> - Convert to Model refuses in shot scenes.
> - I don't know if Publish and Build still recognise an asset after Maya's own Import from Reference.
>
> I'll check both before building. If either blocks it, I'll fix that first.
>
> **One more question about models and environments:** at the moment Build loads a model as a Maya reference or a USD stage. Should it also offer the FBX and OBJ that a model publish writes? Or are those for other programs only (Unreal, Blender, Substance), with Maya always using the Maya or USD file?

**Project lead:**

> my answer to question one should have read 'on motion'. On your final question - Yes for all file types please available for all departments. Artists solve problems creativly and they find unexpected uses for things. We need to support that.

**Claude:**

> I've written today's decisions into spec §4o, including the rule that every published file type is available to every department. Your words are quoted there, with the reasoning about artists finding unexpected uses for things.
>
> I've only made a local edit so far: nothing is committed or pushed, and none of the Build code has changed yet.
>
> I haven't quite placed the correction. Your answer to question one began "No if notion has been published by lighting…". With "on motion" in place of "notion", I can't make it read clearly. Did you mean:
>
> - **"No, if nothing has been published by Lighting, nothing should be listed as from Lighting"**? This is how I recorded it in the spec, with [nothing] in brackets.
> - Or is it about the camera question from my last message (whether the camera stays locked), meaning something like "locked on motion", where the animated move is locked but other settings aren't?
>
> The camera question is the last open item:
> - **Should the camera stay locked everywhere except Layout?** Layout makes the camera, so it would be unlocked there.
> - **And what happens to the old lists on H**, such as SEQ010_120's `build_list.json` with the stray rig? I'd suggest Build stops reading them and they're left on H untouched.

**Project lead:**

> can you add the last part of our conversation verabatum to the philosopy document please.
