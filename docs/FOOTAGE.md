# Footage: what we used, and what may go in the demo

Two different questions, with two different answers.

## In the repository: nothing, and that is settled

`samples/` and `out/` are git-ignored. No `.mp4`, `.mov`, `.jpg`, `.png` or
`.wav` is tracked — verified against the published tree. Nothing we do not
own is redistributed by cloning this repo.

What *is* in the repository:

- `docs/sambar_reference.csv` — our own hand-marked annotations of one clip.
  Our work, describing someone else's video.
- `tests/fixtures/silent_pour_observations.json` — a recorded Bedrock
  response. It contains the string `hebbars kitchen`, which the model read
  off a frame. Two words of incidental data, in a test that exists to prove
  we exclude such text.
- `tests/fixtures/video_reviews.json` — observations only. URLs and case ids
  are deliberately kept out of the application and the model prompts.

## In the demo video: unresolved, and it needs a decision

The development footage is third-party:

| clip | source | what it is |
|---|---|---|
| `sambar_clip.mp4`, `pour_a`, `pour_b` | Hebbars Kitchen, YouTube | cut from a sambar recipe video |
| `halwa_15_75`, `halwa_sugar_48_63` | Chef Kunal Kapur, YouTube | cut from a gajar ka halwa video |

Putting any of it in a public YouTube demo republishes someone else's
copyrighted work. The hackathon rules are specific about this:

> Anything you did not write needs a credit and a licence that allows you to
> use it.

A credit we can give. **A licence we do not have** — an ordinary YouTube
upload grants viewers no right to reuse the footage. So the strict reading
is that this footage cannot go in the submitted video as things stand.

We are not lawyers and this is not legal advice. What follows is the set of
options, honestly described, for the team to choose between.

### Option A — ask for permission today

One email to each channel. Costs ten minutes, might well succeed, and
settles the question outright. Even a "yes, with credit" reply by email is
the licence the rule asks for. Do this regardless of which other option you
pick, because it is the only one that removes the problem rather than
managing it.

### Option B — find a Creative Commons cooking clip

YouTube has a Creative Commons filter, and CC-BY permits reuse with
attribution. No filming, and the licence question disappears.

The risk is fit: the demo needs a clip with burned-in instruction cards for
the caption half, and a silent pour with no readable label for the AWS half.
A random CC clip may have neither, and hunting for one could burn the time
we have left. Worth thirty minutes, not worth four hours.

### Option C — brief excerpts, credited, mostly shown through the app

Keep every excerpt to a few seconds; show the footage mainly as it appears
*inside the app* — small checkpoint thumbnails and the source crops — rather
than full-frame playback; credit both channels on screen and in the
description with links.

This is the classic shape of fair dealing for review or criticism: a short
excerpt, used to demonstrate a tool, in no way a substitute for watching the
original recipe. It satisfies "a credit". It does **not** satisfy "a licence
that allows you to use it" on a strict reading of the rule.

### Option D — cut the footage from the demo entirely

Show the app only: the ingredient list, the review panel with its crops, the
JSON. Keeps us clean, and loses the AWS section, which is the part the rules
require the video to show. **Not recommended** — it trades a licence risk
for a rules failure.

## Recommendation

**Do A today, in parallel with whatever else.** Then C as the working plan,
with the excerpts short and the credits unmissable, unless a permission
reply arrives and makes it moot. B only if someone has a spare half hour.

Whatever is chosen, the credit belongs in three places: on screen as the
footage plays, in the YouTube description with links to the original
videos, and in the submission write-up.
