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

**On screen.** Side by side, `pour_a` and `pour_b`. A caption on screen for
the whole shot: **"Same footage. Only the caption is covered."**

> These are the same two seconds of video. In the version on the right we
> covered the caption — nothing else changed.
>
> On the left, the caption is readable and you get one and a half cups of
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
| 1 | Winter kitchen / grandmother, steam | **Licensed stock only** | 10 s, no dialogue. Cut it rather than use unlicensed footage |
| 2 | Tidy recipe app | Screen recording | 3 s, any recipe site |
| 3 | Ingredient list with pills | App, local mode | Scroll slowly |
| 4 | Turmeric crop + correction | App review panel | Record in one take |
| 5 | Silent clip, local → insufficient | App, `pour_b.mp4` | ready now |
| 6 | Silent clip, AWS on → step + question | App, `pour_b.mp4` | **needs the approved Bedrock run** |
| 7 | Sidebar tick + usage line | App | 3 s, must be legible |
| 8 | Label visible vs hidden, side by side | `pour_a` / `pour_b` | 8 s split screen |

## The footage: existing clips only

**We are not filming anything.** The demo uses the clips we already have.

| section | clip | why it works |
|---|---|---|
| caption-led quantities, correction | `sambar_clip.mp4` | 26 events, 14 sourced quantities, 5 open questions, 5 checkpoint photos |
| local vs AWS on a silent clip | `pour_b.mp4` | local returns *insufficient*; nothing to read, nobody listened |
| the controlled pair | `pour_a.mp4` / `pour_b.mp4` | same two seconds, the caption covered in one |

All of it is third-party YouTube footage. **Read
[FOOTAGE.md](FOOTAGE.md) before recording** — the licensing question is
open, and the hackathon rules ask for "a credit and a licence that allows
you to use it". A credit we can give; a licence we do not yet have.

Nothing in this script claims we recorded any of it, and nothing in the
voiceover should either.

Verify the pair still behaves before you record:

```bash
.venv/bin/python scripts/prepare_demo_clip.py samples/pour_a.mp4 samples/pour_b.mp4
```

```
labelled    publishes [('water', '1.5', 'cup')]   PASS
covered     publishes nothing                      PASS
covered     identifies nothing                     PASS
```

It exits non-zero if any of the three fails, and makes no network call.

### What not to show

- **Gajar Ka Halwa has no checkpoint photos.** All five of its steps are
  ingredient additions, and photos attach to action steps. It is a good
  recipe to show as a list, a poor one to show as a photo story.
- **The full sambar video runs two recipes at once** — the sambar and the
  masala powder — and the app does not separate them. Do not scroll through
  all 52 steps on camera; it invites the question we cannot yet answer.
  `sambar_clip.mp4` is the 120-second cut and does not have this problem.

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
