# Demo video: script and shot list

Target **2:30**, hard ceiling 3:00. Public or unlisted on YouTube.

Rule being satisfied: *"Your project has to use AWS, and your demo video has
to show it. Naming AWS in the writeup alone is not enough."* Section 3 is
where that happens, and it is the part to protect if anything has to be cut.

**Before recording, read the checklist in `docs/SUBMISSION.md`.** The
claims below are only true of a build that passes it.

---

## 1 · The problem (0:00 – 0:25)

**On screen.** A phone propped against a jar in a winter kitchen; a
grandmother cooking. Steam. Then a recipe app showing a tidy "1 tsp
turmeric".

**Voice.**

> Winter is when the recipes that were never written down get cooked. Gajar
> ka halwa, when the red carrots come in. Sarson da saag. Gond ke laddoo.
> Made once a year, from memory, by someone who never measured anything.
>
> *Thoda sa.* *Do chammach.* *Andaaz se* — by feel. And half of what she
> taught, she never said out loud. She pointed at the pan.
>
> Every app that turns a video into a recipe fills that in with a number
> that sounds right. Andaaz Se won't. If nobody said how much, it stays
> blank and asks you.

*Cut hard at 0:25. Do not explain the architecture.*

---

## 2 · Source-backed quantities, and a correction (0:25 – 1:05)

**On screen.** The app, local mode, the caption-led clip already processed.
Timestamps below are the verified ones from `sambar_part.mp4` — if you
record a different cut, re-read them off the screen rather than reusing
these.

**Beat 1 — a quantity with a source.** The ingredient list. Point at
`1/2 cup toor dal · On screen · 0:02` with `read as: "TOOR DAL - half cup,
rinsed"` beneath it, then `1.5 cup water · On screen · 0:12`.

> Every amount says where it came from. Half a cup of dal — that was on
> screen at two seconds, and this is the text it was read from. Water at
> twelve seconds. Not inferred, read.

**Beat 2 — the correction.** Scroll up to the question panel. The crop is
visible: `TURMERIC - 1/4th tsp`, the superscript "th" merging into the 4.

> This one it would not publish. The reader saw "174". Look at the crop —
> that's the "th" of "one quarter" running into the 4. It could have printed
> a hundred and seventy-four teaspoons of turmeric and nobody would have
> checked. Instead it asks. And notice it isn't offering 174 as an option.

Click **Something else**, type `quarter teaspoon`, press **Save that**.

> One click.

Show `1/4 tsp turmeric · You confirmed · 0:06`, the step becoming
`Add 1/4 tsp turmeric`, the count going `6 supported · 1 read but not
settled` → `7 supported`, and `read as: "TURMERIC.-174" tsp"` still beneath.

> And it keeps what it originally read, so you can always see what it was
> unsure about.

---

## 3 · What AWS adds (1:05 – 2:00) — **the required section**

**On screen.** The silent pour clip. No narration, no text on screen, no
label on the jug.

**Beat 1 — local.** Run it locally. Result banner: *insufficient*.

> Locally, nothing. No text to read, no narration to listen to. It says so —
> and notice it says *nobody looked at the pictures*, not *there was nothing
> there*. Those are different facts.

**Beat 2 — AWS on.** Click **Read it, and use AWS too**.

> Now Amazon Bedrock — Nova Lite — looks at the frames.

Show the result appear: one step, flagged **Seen only**.

> A step appears. Something is being poured into a pot. Bedrock saw the
> action that local OCR had no way to find.

**Beat 3 — the restraint.** Point at the step text and the question.

> And here is the part I care about. The model said *water*. It's probably
> right — yellow grains, clear liquid, it's dal. But nobody *said* water, and
> no label showed it. So "water" is not in the step. It's in the question.
>
> AWS gave us the action. It doesn't get to name the ingredient.

Point at the sidebar tick and the usage line naming the frames and calls.

---

## 4 · Close (2:00 – 2:30)

**On screen.** Side by side, the two versions. A caption on screen for the
whole shot: **"Same take. Only the card is covered."**

> These are the same take. We filmed it once, and in the version on the
> right we covered the card — nothing else.
>
> On the left, the card is readable and you get one and a half cups of
> water, sourced to the frame it was read from. On the right, the number is
> gone. Not guessed. Gone.
>
> Two hundred and two tests, all offline. Every number traceable to the
> frame it came from. Anything it couldn't read is a question, not a guess.
>
> One winter's cooking, written down without being invented.
>
> Andaaz Se. The recipe she actually gave you.

---

## Shot list

| # | Shot | Source | Notes |
|---|---|---|---|
| 1 | Winter kitchen / grandmother, steam | **To film, or licensed stock** | 10 s, no dialogue needed |
| 2 | Tidy recipe app | Screen recording | 3 s, any recipe site |
| 3 | Ingredient list with pills | App, local mode | Scroll slowly |
| 4 | Turmeric crop + correction | App review panel | Record in one take |
| 5 | Silent clip, local → insufficient | App | **Needs the replacement clip** |
| 6 | Silent clip, AWS on → step + question | App | **Needs the verified Bedrock run** |
| 7 | Sidebar tick + usage line | App | 3 s, must be legible |
| 8 | Label visible vs hidden, side by side | Edited | 8 s split screen, **new clip only** |

## The clip — blocking, and the only thing that is

The development clips `pour_a.mp4` / `pour_b.mp4` are cut from a third-party
YouTube video and carry a visible channel watermark plus a black rectangle
where we covered the caption. They stay as the regression fixture — that
watermark is the exact shape that caused the bug, and
`tests/test_silent_pour.py` replays it. **They must not appear in the public
demo.**

### What to film

**One take, 8–10 seconds, on a phone held still.**

- A pot of any yellow grain — dal, rice, moong.
- A plain glass jug or tumbler of water.
- A handwritten card propped in frame reading **`WATER - 1.5 cup`**: block
  capitals, thick marker, flat to the camera, in shot for the whole pour.
- Pour the water in. No voices.

The **jug, the pour and the pot must stay visible throughout** — those are
what Bedrock has to see in the covered version, and they are the whole
point of that half of the demo. Put the card somewhere it can be covered
by a rectangle without hiding any of them: beside the pot, not in front of
it.

Eight to ten seconds, because the vision branch plans one request per
twelve-second window. Longer plans two, and the approval is written for
one.

### The two versions

Both come from that single take. Say so on screen and in the voiceover.

- **A — labelled.** The take as filmed. Local OCR reads the card and
  publishes `1.5 cup water`.
- **B — covered.** The same frames with **only the card covered**. Local
  OCR has nothing to read, and Bedrock is what finds the pour.

Identical footage, one difference, which is the entire argument: the number
disappears when its source does, rather than being guessed. Same controlled
pair as `pour_a` / `pour_b`, but ours to publish.

Strip audio from **both** exports; keep the original recording untouched as
the master.

```bash
# A - labelled, audio stripped, original left alone
ffmpeg -i <original> -an -c:v libx264 -crf 20 samples/pour_label.mp4

# B - the same take with only the card covered.
# Adjust x/y/w/h to the card; check it covers nothing else.
ffmpeg -i samples/pour_label.mp4 \
       -vf "drawbox=x=W*0.30:y=H*0.74:w=W*0.40:h=H*0.14:color=black@1:t=fill" \
       -an -c:v libx264 -crf 20 samples/pour_covered.mp4
```

Then check the rectangle covers the card and nothing else:

```bash
ffmpeg -i samples/pour_covered.mp4 -frames:v 1 -ss 4 /tmp/check.jpg
```

### Then, before anyone calls AWS

```bash
.venv/bin/python scripts/prepare_demo_clip.py \
    samples/pour_label.mp4 samples/pour_covered.mp4
```

It runs **both** versions through the real pipeline with the cloud off,
prints the two local results side by side — the labelled one should publish
`1.5 cup water`, the covered one should publish nothing — and writes out the
exact frames a Bedrock request would carry for the covered version, so the
approval is given against the images themselves.

It makes no network call. Audio is stripped and the original is left alone
if either file still has a track.

**It should also be committed to the repository.** It is ours, it is small,
and it turns "bring your own video" into "clone this and run the exact
demo".

## Screen states to record

Capture each of these as a still or a short take, so editing does not depend
on the app behaving on the day.

**A, B and C were re-verified in the app on 18 Dec and are recordable
today** — the exact on-screen strings are given below, so the voiceover can
be cut against them before the pour clip exists.

| State | How to reach it | Must be legible |
|---|---|---|
| A — ingredient list | caption clip, local mode | the `On screen` pill and the timestamp |
| B — turmeric question | scroll the review panel | the crop, with the "th" merging into the 4 |
| C — after correction | type `quarter teaspoon`, Save | `1/4 tsp turmeric · You confirmed` |
| D — silent clip, local | new clip, **Read it locally** | the `insufficient` banner and its reason |
| E — silent clip, AWS | same clip, **Read it, and use AWS too** | the step, and the **Seen only** badge |
| F — the question | same screen as E | that the offered name is a candidate, not the step |
| G — usage line | below the method | the frame and call counts |
| H — exported JSON | **Download what we found** | identity unknown, amount null |

D and E are the submission. If anything has to be cut, cut A, C or H.

### Verified on-screen strings (A–C)

Recorded from a live local run of the caption clip, 18 Dec:

- **A** — `1/2 cup  toor dal  [On screen]  0:02`, with
  `read as: "TOOR DAL - half cup, rinsed"` beneath it, then `rinsed`.
  Also `1.5 cup  water  [On screen]  0:12`.
- **B** — `At 0:06, how much turmeric?`, the crop, then
  `read as: "TURMERIC.-174" tsp"` and two warnings:
  *the reader was unsure of the characters* /
  *frames of this caption disagreed about the digits*.
  The options are **Something else** and **Leave it unknown** — there is no
  numeric candidate here, which is the point: it would not offer 174.
- **C** — after typing `quarter teaspoon`:
  `1/4 tsp  turmeric  [You confirmed]  0:06`, the step becomes
  `Add 1/4 tsp turmeric`, the count goes from
  `6 supported · 1 read but not settled` to `7 supported`, and the original
  `read as: "TURMERIC.-174" tsp"` is still shown underneath.

The sidebar during a local run reads `— Listen (AWS) · local preview:
nothing was uploaded` and `— Look at the food (AWS) · local preview: no
images were sent`. Worth a half-second on screen: it shows AWS was genuinely
off for the local half of the comparison.

## Recording notes

- Window at **1280×720 or larger**, browser zoom 110–125%. Text under ~16 px
  is unreadable after YouTube compression.
- Light theme. The app pins it; confirm before recording.
- No cursor hunting. Rehearse each click.
- Keep the AWS section in one unbroken take if you can — a cut there reads as
  something being hidden.
- Pre-process both clips before recording. Do not film a progress spinner.
- If you are showing a saved run rather than a live call, **say so on
  screen**. `docs/SUBMISSION.md` has the wording.
