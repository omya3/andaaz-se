# Andaaz Se

From a cooking video to a recipe you can check.

Two things go missing when a family recipe is written down. The quantities
were never numbers — *thoda sa*, *do chammach*, *andaaz se*. And half the
instructions were never spoken at all: she pointed at the pan, said *ab aisa
dikhna chahiye*, and the microphone got nothing.

Andaaz Se keeps both. Every amount carries where it came from. Every moment
someone showed instead of told gets the actual frame from the video, so you
can see what they meant. And everything it could not read stays blank, with
a question attached, instead of being filled in with a plausible number.

Winter is when most of these recipes actually get cooked — gajar ka halwa
when the red carrots arrive, sarson da saag, gond ke laddoo — made once a
year from memory and rarely written down. That is the footage this was
built and tested against, and the example recipe in the app is a gajar ka
halwa.

## Setup

Prerequisites: **Python 3.11+**, **ffmpeg** (with `ffprobe`), **Tesseract**
with at least the `eng` language pack. On macOS:

```bash
brew install ffmpeg tesseract
```

Then, from a fresh clone:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Check what your machine can do. This touches no network and no account:

```bash
.venv/bin/python scripts/smoke_test.py --offline
```

Run the app:

```bash
.venv/bin/streamlit run app.py
```

Open the sidebar, press **Load the example recipe** to see the layout with
canned data, or drop in a video and press **Read it locally**.

### Trying it on a video

Any cooking video works. Nothing in the code is keyed to a particular file,
there is no dish list and no filename ever reaches the extraction logic.

```bash
.venv/bin/streamlit run app.py          # then drop a clip in, press "Read it locally"
```

It works best on the kind of clip this was built for: instructions written on
screen, music instead of narration. A clip with neither text nor speech is
the case the optional Bedrock branch exists for — see below.

**Most development footage is not in this repository.** The clips we tuned
against are third-party YouTube videos we have no right to redistribute, and
`out/` holds frames cut from them, so both directories are git-ignored.

`docs/sambar_reference.csv` — the hand-marked answer key, 30 rows — **is**
here, so the scorer and its matching rules can be read and argued with
without the footage. The numbers below need `samples/sambar_clip.mp4`, which
is not ours to ship.

## What runs locally

Everything in the first pass. A lot of Indian cooking videos have no
narration: the instructions are drawn onto the picture and the soundtrack is
music, so a speech service has nothing to work with and the recipe is sitting
in the pixels.

So the local pass is `ffprobe` to see what is in the file, one sequential
decode at 2 fps, Tesseract over prepared frames, and all the matching and
deciding in Python. No credentials, no upload, nothing billed.

## Optional: Amazon Bedrock for what the camera saw

Local OCR reads text. It cannot read a clip that has no text in it — someone
silently pouring a liquid into a pot produces nothing at all.

Amazon Bedrock (Nova Lite) looks at selected frames and reports what is
visible. What it returns enters the same evidence layer as everything else,
as **one witness**: it can add a step, or raise a question, but it cannot
publish a quantity on its own, and it is never allowed to name an ingredient
into the recipe. A model watching a clear liquid go into a pot of yellow
grains will say "water", because that is what it usually is. That goes to the
cook as a question and stays out of the step.

To switch it on, copy `.env.example` to `.env` and set:

```
AWS_REGION=ap-south-1
BEDROCK_VISION_MODEL_ID=apac.amazon.nova-lite-v1:0
```

Credentials come from an ordinary AWS profile — `aws configure --profile
<name>`, then `export AWS_PROFILE=<name>` before launching. Nothing in this
repository stores a key, and `.env` is git-ignored.

In the app, **Read it, and use AWS too** is the opt-in. Local runs never
reach the network. Frame sampling is capped in `andaaz/vision.py`
(`MAX_IMAGE_CALLS = 10`, `MAX_IMAGES_PER_CALL = 8`) and the budget is spent
before each call, so a loop cannot run away with your bill.

Note that `apac.amazon.nova-lite-v1:0` is a geographic inference profile and
may route within APAC rather than staying in India. Check that against your
own policy before enabling it.

## Current limitation: speech

**The speech branch does not work on our account.** Amazon Transcribe returns
`SubscriptionRequiredException`, including on a read-only job listing. A
support case is open.

The code in `andaaz/transcribe.py` is written and unit-tested against mocked
responses, including that exact exception — but it has never completed a real
call, so treat it as unverified. When it fails, it fails as itself: the
speech branch reports `failed`, presence stays `unknown`, and every other
branch finishes normally. A service that fell over tells you nothing about
whether anyone was speaking, and the app does not pretend otherwise.

## What it will not do

The rules that cost the most to implement, and matter most:

- **Corroboration gates a number, not confidence.** Tesseract was 97% sure a
  caption read `174 tsp`. It said `1/4th tsp`. A number is published only
  when several distinct frames read it the same way; otherwise it becomes a
  question with the crop attached.
- **One witness is one witness.** An automatic caption of a sentence, a
  second OCR pass over the same pixels and a translation all carry their
  parent's lineage. They cannot corroborate it.
- **No conversions across what nobody stated.** A katori is not 150 ml. Two
  *chammach* is two spoonfuls of unstated size. Five whistles is five
  whistles, never twenty minutes.
- **Repeats stay separate.** Water at 0:27 and water at 1:08 are two
  instructions. Merging by ingredient name deletes a step.
- **"Found nothing" and "could not look" are different answers.** A speech
  job that timed out never becomes "there was no narration".
- **Nothing in the preview becomes a step.** A title card reading *15 Mins*
  is a title, not a cooking time.
- **Raw video text is never an instruction.** Step text is generated from
  fields that have evidence behind them; the source text sits beside it as a
  quotation. Text in a video is untrusted input.

## Measured, on the development clip

```bash
.venv/bin/python scripts/score_clip.py samples/sambar_clip.mp4 docs/sambar_reference.csv
```

A 120 s clip with music, no subtitle track, and 27 hand-marked captions,
read locally with no AWS:

| | as produced | after corrections | target |
|---|---|---|---|
| Captions recovered | 22 / 27 | — | ≥ 20 |
| Ingredients in the right step | 20 / 20 | — | ≥ 18 |
| Quantities, precision | 14 / 14 | 18 / 18 | — |
| Quantities, recall | 14 / 18 | 18 / 18 | ≥ 14 |
| Published values that were **wrong** | 0 | 0 | 0 |
| Output no source supports | 0 | 0 | 0 |
| Cooker settings, recall | 0 / 2 | 0 / 2 | — |

"After corrections" is the same run once the open questions are answered
from the reference — what a cook gets after a minute in the review panel.
Both whistle cards are missed by local OCR; that is the honest result and it
is why the Bedrock branch exists.

**This is the only clip we have an independent reference for**, so it is the
only one we quote figures from. Six other recordings have been run and
inspected — see [FINAL_VALIDATION.md](docs/FINAL_VALIDATION.md) — but
inspecting output is not measuring it, and nothing there is a score.

One clip, English captions, and the preprocessing was chosen after looking at
this footage. It says nothing about Hindi OCR, code-switched speech, or a
noisy kitchen. `docs/ACCURACY_REPORT.md` has the full before/after and the
limitations; `docs/ACCEPTANCE.md` has what still needs fresh footage.

## Tests

```bash
.venv/bin/python -m pytest -q
```

256 tests, all offline — sockets are blocked at the fixture level, so a test
cannot quietly call out or bill anything. From a fresh clone with no sample
media you will see **245 passed, 11 skipped**: the eleven need a video file
and skip cleanly rather than failing. They cover the amount grammar, the
assembly rules, the shared publish decision, six reconciliation cases from
reviewed videos, eight combinations of available input streams, and a
controlled pair of silent clips where the only difference is whether the
caption is visible: the amount has to disappear with it.

## Layout

```
andaaz/
  config.py      per-branch capability checks
  models.py      evidence, claims, events, questions, run
  lexicon.py     ingredient, unit and vagueness vocabulary, several scripts
  quantities.py  the amount grammar, and the refusal to publish a bad read
  attach.py      which number belongs to which ingredient
  decide.py      one publish decision, shared by every path
  media.py       ffprobe inspection, fixed-rate decoding, subtitle export
  captions.py    Tesseract over prepared frames, merged into caption cards
  vision.py      Amazon Bedrock, budgeted, with returned ids validated
  transcribe.py  Amazon Transcribe (written, unverified — see above)
  timeline.py    sections, stages, events, questions, recipe projection
  reconcile.py   the same decisions, with no media involved
  validate.py    the last gate; it may take a published field back
  pipeline.py    branches that fail independently
app.py           the screen
scripts/         setup, scoring, clipping, preflight
docs/            research, acceptance plan, accuracy report, reference data
```

## Credits

**Libraries.** Streamlit, boto3, python-dotenv, Pillow, NumPy and pytest, all
under their own licences — see `requirements.txt`. ffmpeg and Tesseract OCR
are external binaries, installed separately, and are not redistributed here.

**Media.** No third-party video is included in this repository. Development
clips came from public YouTube cooking videos and are git-ignored; the four
reviewed videos are credited by URL in `docs/RESEARCH.md`. The reviewed-case
fixture in `tests/fixtures/video_reviews.json` holds observations only, with
URLs and case ids kept out of the application and model prompts.

**AWS.** Amazon Bedrock (Nova Lite) and Amazon Transcribe, via boto3.

**AI coding tools.** Built with Claude Code (Claude Opus 5) throughout. An
earlier Gemini report on four YouTube videos was used to design the offline
review cases; those four videos were not independently replayed, and the
fixture records that.

**Licence.** MIT — see [`LICENSE`](LICENSE).

**Provenance.** Implementation began on 17 December 2026, inside the
hackathon window, and the git history reflects that. Commit timestamps alone
do not establish eligibility: the research notes in `docs/RESEARCH.md` draw
on reading done before the clock started, which the rules permit as
preparation. If any code predates the window, say so rather than relying on
the dates.
