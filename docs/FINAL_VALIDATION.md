# Final validation

Every video we have, through the offline pipeline, 18 December 2026. No AWS
call was made for any of it: `allow_cloud=False` throughout.

Each clip ran in its own process, so nothing carried over between runs.

```bash
.venv/bin/python -m pytest -q   # 256 passed, all offline
                                # 245 passed / 11 skipped without sample media
```

## The live Bedrock run — done, and it passed

One Converse request, as approved, on `pour_b.mp4`.

```
usage   bedrock_calls 1, images_sent 1, attempts_left 18
        input_tokens 1087, output_tokens 88
speech  skipped - "this file has no audio track"  (no upload possible)
```

| criterion | result |
|---|---|
| detects the pouring action | yes — one `visual_only` step |
| links a frame that shows it | yes — `f00002` at 1.00 s, checkpoint photo written and inspected |
| liquid identity unresolved | yes — `not identified`, `identity_status=unknown` |
| no unsupported quantity | yes — 0 published, validation reports no problems |
| asks the right question | yes — *"At 0:01, what went into the pan?"*, offering the model's "water" as a labelled candidate |
| watermark suppressed | yes — `hebbars kitchen` classified as a note, in no step |
| UI and JSON agree | yes — export carries no path, no credential, no published value |

The model said *"Pouring water into a pot"*. The word "water" appears in the
evidence and in the question. It does not appear in the step.

## What ran

| video | length | audio | result | events | published | questions |
|---|---|---|---|---|---|---|
| `pour_a.mp4` | 2.5 s | no | partial | 1 | 1 | 0 |
| `pour_b.mp4` | 2.5 s | no | insufficient | 0 | 0 | 0 |
| `halwa_sugar_48_63.mp4` | 15 s | no | partial | 1 | 1 | 0 |
| `halwa_15_75.mp4` | 60 s | yes | partial | 2 | 2 | 0 |
| `sambar_clip.mp4` | 120 s | yes | partial | 26 | 14 | 5 |
| Gajar Ka Halwa (full) | 234 s | yes | partial | 5 | 4 | 0 |
| Quick Sambar (full, 1080p) | 240 s | yes | partial | 52 | 26 | 5 |

Both full-length videos are third-party YouTube downloads and are not in the
repository. See [FOOTAGE.md](FOOTAGE.md).

## One release-blocking defect, found and fixed

**The Gajar Ka Halwa video had never been run.** On its first run it produced
22 events, of which **17 were set decoration**.

That kitchen has a chalkboard on the wall reading *Freshers / Coolers /
Summer Beverages*. Tesseract makes `Fry hpi`, `fry`, `Fry heh`, `Fry hoist`
and `Fry hpi Cogtens. Summer Proventeet ;` of it. Each contains a cooking
verb, so each became a recipe step with a checkpoint photo attached. The
recipe for our showcase winter dish was mostly furniture.

Two approaches were tried and discarded before the right one, which is worth
recording because both looked reasonable:

- **Region persistence.** Does not work: in the sambar clip *every* real
  caption sits in the same lower strip across the whole clip, so position
  over time cannot separate scenery from captions.
- **Grouping by text similarity, then flagging long-lived groups.** Worse.
  At a threshold loose enough to group bad reads of one object, it grouped
  `TURMERIC - 1/4" tsp`, `OIL - 1 tsp`, `JAGGERY -1 tsp` and `SALT - 1 tsp`
  together — because they all end in "tsp" — and destroyed five real cards.

**What actually separates them is corroboration**, which is the rule this
project already uses everywhere else. A card the viewer was meant to read is
held on screen. At 2 fps, the sambar clip's instruction cards are caught 6,
10, 11, 12 and 16 times. The chalkboard is out of focus, half behind the
cook, and reads differently every time, so identical reads never accumulate:
1 to 4, never more.

So a record whose only claim to being a step is a bare cooking verb must now
clear 5 corroborating frames. A **counted setting is exempt** — `WHISTLE`
names a pressure stage even read once, it is far more specific than a bare
verb, and no kitchen set has one written on the wall. Without that exemption
the sambar clip lost its second pressure stage.

| | before | after |
|---|---|---|
| Gajar Ka Halwa | 22 events, 4 published | **5 events**, 4 published |
| `halwa_15_75` | 3 events | **2 events**, both quantities kept |
| `sambar_clip` | 26 events, 14 published, 5 questions | **unchanged** |
| full sambar | 52 events, 26 published, 5 questions | **unchanged** |
| `pour_a` / `pour_b` | — | **unchanged** |

## The ten dimensions

### 1. Ingredient extraction

Gajar Ka Halwa, after the fix — every event, with the card it came from:

```
 19.0s  Add 4 cup carrot      <- "4cup Carrots, grated (thick)"
 53.0s  Add 3/4 cup sugar     <- "3/4 cup, Sugar"
127.5s  Add cardamom          <- "f We tsp Cardamom Powder"  (amount unread)
136.0s  Add 1/2 cup milk      <- "1/2 cup Milk"
179.5s  Add 1/2 cup khoya     <- "/ 1/2 cup Khoya. grated"
```

**Frame-verified by eye:** the carrot card really does read `4 cup Carrots,
grated (thick)` — the quantity is unusual but correct, not a misread.

### 2. Correct and incorrect published quantities

**No wrong published value was found on any video.** Two claims looked
suspicious and both were checked against the source frame:

- `4 cup carrot` (Gajar Ka Halwa) — **verified correct**, the card says so.
- `100 g chilli` (full sambar, 197.5 s) — **verified correct**. The card
  reads `DRIED RED CHILLI - 100 grams`; it belongs to the homemade masala
  powder, not to the sambar.

We are not quoting an accuracy percentage for the two full videos, because
nobody has hand-marked them. The only video with an independent reference is
`sambar_clip.mp4` (`docs/sambar_reference.csv`), and its figures are in
[ACCURACY_REPORT.md](ACCURACY_REPORT.md).

### 3. Missing quantities and questions

`sambar_clip` raises 5 questions; the full sambar 5. **Gajar Ka Halwa raises
none**, and one of its amounts is unread (`f We tsp Cardamom Powder`). The
step says *"Add cardamom (amount not settled)"*, which is honest, but the
cook is not prompted — see Known limitations.

### 4. Repeated additions kept apart

Works, and this is the hardest thing in the pipeline. Full sambar:

```
water          stage 1   26.0s  1.5 cup     stage 2   67.5s  2.5 cup
coconut oil    stage 4  116.0s  2 tsp       stage 4  152.5s  1/2 tsp
               stage 5  166.5s  1/2 tsp     stage 7  195.0s  1/2 tsp
chilli         stage 2   65.5s  1           stage 4  126.0s  2
               stage 7  197.5s  100 g
urad dal       stage 4  123.0s  1 tsp       stage 5  171.5s  2 tbsp
curry leaves   stage 2 / 4 / 6, all vague, all kept separately
```

Four separate additions of coconut oil at four different amounts, none
merged. Merging by ingredient name would have deleted three steps.

### 5. Cooking actions

Recognised where a card states one. After the fix, actions are only built
from cards with real corroboration, so the two full videos produce fewer
action steps than before — correctly, since most of the ones they produced
were furniture.

### 6. Watermark and irrelevant text suppression

**Zero records classified as note, timer or incidental reached a step**, on
any video. `pour_b`'s `hebbars kitchen` watermark is classified as a note
and excluded; this is pinned by 13 tests in `tests/test_silent_pour.py`.

### 7. Multiple recipe components — **fixed since the first pass**

The full sambar video contains **two recipes**: the sambar, and the homemade
masala powder made from scratch. It used to present them as one sequence, so
a reader following it straight through would add 100 g of dried red chilli
to their sambar. Every number was sourced and correct; the structure
misled.

A component heading is now detected generically — a card that names a kind
of preparation, carries no amount and no verb, names no ingredient we know,
reads like words, and is followed by ingredient cards. No dish name, file
name or timestamp is special-cased. On the full sambar it finds exactly one:

```
--- (the dish itself) ---        16.0s - 133.0s   sambar
--- Homemade Masala Making ---  148.5s - 226.5s   including the 100 g chilli
```

and on every single-recipe video it finds none. The boundary is **put to the
cook rather than asserted**: *"At 2:28, does a separate preparation start
here?"* Answering "no, same recipe" puts the steps back into one sequence.

Chronology, evidence and timestamps are untouched — the labelling only says
which of the things being made each step belongs to.

### 8. Source photographs and timestamps

| video | photos on disk | steps with a photo |
|---|---|---|
| `sambar_clip` | 5 | 5 |
| full sambar | 13 | 13 |
| everything else | 0 | 0 |

Every photo that exists is attached to a step and opens. Gajar Ka Halwa gets
none: checkpoint photos attach to *action* steps, and after the fix all five
of its events are ingredient additions. Not a defect, but worth knowing
before recording — **the halwa video has no checkpoint photos to show.**

### 9. Unavailable speech recognition

Correct, and the distinction the project cares about is preserved:

```
no audio track at all   -> skipped, presence "absent"
audio present, cloud off -> skipped, presence "unknown"
```

`pour_a`, `pour_b`, `halwa_sugar` report **absent** — there is genuinely no
audio. The other four report **unknown** — there is audio and nobody
listened. Every result that had audio says so in its reason line: *"nobody
listened to the audio"*.

**Amazon Transcribe has still never completed a transcription job on this
account.** It returns `SubscriptionRequiredException`, including on a
read-only job listing. The branch is written and unit-tested against mocked
responses — that exception included — and remains unverified against the
real service. This is the one limitation that no amount of offline work can
close.

### 10. UI and exported JSON

Checked on `sambar_clip` through the running app: the ingredient list, the
step text, the review panel and the downloaded JSON all read from the same
claims. A correction typed in the panel (`quarter teaspoon`) updates the
ingredient line, the step text and the count together, and the exported JSON
carries the confirmed value with the user's own evidence record. The original
misreading stays visible underneath.

## Known limitations

- **Corrections can be made more than once.** A question used to point at
  the ingredient's *name*, so answering it renamed the use and the question
  then pointed at nothing: the second correction silently failed, and the
  history recorded a rename that had not happened. A use now carries a
  stable id, and nothing is written down until the field has been found, so
  a lookup that fails leaves no trace. Saved runs whose questions name the
  ingredient still resolve. 13 tests in `tests/test_corrections.py`.
- **A model's description is attributed on screen.** The "what the camera
  saw" block names the model, is badged *AI observation*, is shown as a
  quotation, and carries a warning that any ingredient it names is a guess
  until confirmed. 9 tests in `tests/test_presentation.py` drive the real
  Streamlit script and read what came out, because three leaks in a row
  were in renderings while the data underneath was correct.
- **A candidate ingredient is never shown as a confirmed one.** When the
  identity comes from counting look-alike character swaps rather than from
  reading, every surface says *an unidentified ingredient (needs checking)*
  and withholds the amount; the candidate appears only in the question,
  beside what the card actually read. Confirming it updates the step, the
  recipe view and the export together, and the original reading and every
  answer are kept. 15 tests in `tests/test_uncertain_identity.py`.
- **An unreadable amount asks nothing unless it looks like a number.**
  `f We tsp Cardamom Powder` yields status `unknown` and no question,
  because the near-miss machinery only covers number *words*. A cook gets
  "amount not settled" and no prompt.
- **Character misreads: partly recovered.** The halwa card `1 tbsp Desi
  Ghee` reads as `1 thsp Desi Chee`. A word within two look-alike character
  swaps of an ingredient we know is now offered as a **candidate**, so the
  step appears as *"Add ghee (amount not settled)"* and the cook is asked
  *"the card reads '1 thsp Desi Chee'. Is that ghee?"* — with the amount
  withheld, because an amount of something we cannot name is not a
  measurement. It is never promoted automatically.
  **`1 Ubsp Pista, chopped` is still lost**: pista is not in the lexicon at
  all, so there is nothing to be a near miss of. No amount of OCR
  correction recovers a word we have never heard of.
- **Ingredients outside the lexicon are only recovered in card shape.**
  `BUTTER - 100 g` works; `100 g butter` does not.
- **No checkpoint photos on addition-only videos.** Dimension 8.
- **Only the `eng` Tesseract pack.** Devanagari is reported unread, never
  guessed.
- **Accuracy figures exist for one clip only.** `sambar_clip.mp4`, against
  `docs/sambar_reference.csv`. Nothing here should be read as a general
  accuracy claim; the two full videos have no independent reference and we
  have not marked one.

## Outstanding

- ~~One live Bedrock request, awaiting approval.~~ **Done** — one Converse
  request, approved and executed, result at the top of this document. No
  further AWS call is needed for the submission.
- **Footage licensing for the public demo** — unresolved, see
  [FOOTAGE.md](FOOTAGE.md).
- **MIT licence** pending confirmation from all three team members.
- **Event-eligibility confirmation**: commit dates alone do not establish
  that no code predates 17 Dec 08:00 IST.

### The payload that was sent

Reconfirmed with `scripts/prepare_demo_clip.py` before the call, and this is
what went:

```
clip        pour_b.mp4, 2.5 s, no audio stream
images      1, at 1.00 s, 72 KB
requests    1 Converse  (ceilings: 10 calls, 8 images per call)
model       apac.amazon.nova-lite-v1:0
region      ap-south-1
```

The speech branch cannot run on this file: it has no audio track, so no
upload is possible. SDK retries are set to `total_max_attempts=1`, and
`look()` sends each window once with no application-level retry.

The APAC inference profile may process the images anywhere within APAC
rather than only in Mumbai.
