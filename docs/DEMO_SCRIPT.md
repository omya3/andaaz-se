# Demo video: script and shot list

Target **2:30**, hard ceiling 3:00. Public or unlisted on YouTube.

Rule being satisfied: *"Your project has to use AWS, and your demo video has
to show it. Naming AWS in the writeup alone is not enough."* Section 3 is
where that happens, and it is the part to protect if anything has to be cut.

**Before recording, read the checklist in `docs/SUBMISSION.md`.** The
claims below are only true of a build that passes it.

---

## 1 · The problem (0:00 – 0:25)

**On screen.** A phone propped against a jar in a kitchen; a grandmother
cooking. Then a recipe app showing a tidy "1 tsp turmeric".

**Voice.**

> My grandmother never measured anything. *Thoda sa*. *Do chammach*. *Andaaz
> se* — by feel. And half of what she taught, she never said out loud. She
> pointed at the pan.
>
> Every app that turns a video into a recipe does the same thing with that:
> it fills in a number that sounds right. Andaaz Se won't. If nobody said how
> much, it stays blank and asks you.

*Cut hard at 0:25. Do not explain the architecture.*

---

## 2 · Source-backed quantities, and a correction (0:25 – 1:05)

**On screen.** The app, local mode, caption-led clip already processed.
Scroll the ingredient list — each line has a pill reading `On screen` and a
timestamp.

**Beat 1 — a quantity with a source.** Point at `1.5 cup water · On screen ·
0:26`, and the line under it: `read as: "WATER - 1.5 cup"`.

> Every amount says where it came from. That one was on screen at twenty-six
> seconds, and here is the text it was read from.

**Beat 2 — the correction.** Scroll to the turmeric question. The crop is
visible: `TURMERIC - 1/4th tsp`, with the superscript "th" merging into the
4.

> This one it would not publish. The reader saw "174". Look at the crop —
> that's the "th" of "one quarter" running into the 4. It could have printed
> 174 and nobody would have checked. Instead it asks.

Click **Something else**, type `quarter teaspoon`, press **Save that**.
Show the line become `1/4 tsp turmeric · You confirmed`, and the step text
update.

> One click. And it keeps what it originally read, so you can always see what
> it was unsure about.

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

**On screen.** Side by side: the same two seconds of footage, label visible
and label blacked out.

> Same clip. Left, the label is visible and you get one and a half cups of
> water. Right, we blacked the label out — and the number is gone. Not
> guessed. Gone.
>
> A hundred and ninety-nine tests, all offline. Every number traceable to the
> frame it came from. Anything it couldn't read is a question, not a guess.
>
> Andaaz Se. The recipe she actually gave you.

---

## Shot list

| # | Shot | Source | Notes |
|---|---|---|---|
| 1 | Kitchen / grandmother | **To film, or licensed stock** | 10 s, no dialogue needed |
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

What to film: **ten seconds, on a phone.** A pot of any yellow grain
(dal, rice, moong). A plain glass jug or tumbler of water. Pour it in. No
voices. Hold the camera still.

**Film it once, with a handwritten card propped in frame reading
`WATER - 1.5 cup`** — block capitals, thick marker, flat to the camera, in
shot for the whole pour. That one take gives both halves of the demo:

- **version A** — the take as filmed. Local OCR reads the card and publishes
  `1.5 cup water`.
- **version B** — the same take with the card blacked out in editing. Local
  OCR has nothing, and Bedrock is what finds the pour.

Identical footage, one difference, which is the entire argument: the number
disappears when its source does, rather than being guessed. It is also the
same controlled pair as `pour_a` / `pour_b`, but ours to publish.

```bash
# version B, from version A, once you know where the card sits
ffmpeg -i pour_label.mp4 -vf "drawbox=x=W*0.3:y=H*0.75:w=W*0.4:h=H*0.12:color=black@1:t=fill" \
       -an -c:v libx264 -crf 20 pour_nolabel.mp4
```

Ten seconds matters. The vision branch plans one request per twelve-second
window, so a clip longer than that plans two, and the approval is written
for one. `scripts/prepare_demo_clip.py` trims if needed, but filming it
short is cleaner.

Once it exists:

```bash
.venv/bin/python scripts/prepare_demo_clip.py <path-to-clip> --start 0 --seconds 10
```

That strips audio if the phone recorded any (keeping the original), runs the
local baseline through the real pipeline with the cloud off, and writes out
the exact frames a Bedrock request would carry — so the approval is given
against the images themselves. It makes no network call.

**It should also be committed to the repository.** It is ours, it is small,
and it turns "bring your own video" into "clone this and run the exact
demo".

## Screen states to record

Capture each of these as a still or a short take, so editing does not depend
on the app behaving on the day.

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
