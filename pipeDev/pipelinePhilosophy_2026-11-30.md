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
