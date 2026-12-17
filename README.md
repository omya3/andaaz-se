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

## It runs on a laptop with no account

A lot of Indian cooking videos have no narration. The instructions are drawn
onto the picture and the soundtrack is music, so a speech-to-text service has
nothing to work with — the recipe is sitting in the pixels.

So the first pass is entirely local: `ffprobe` to see what is in the file,
one sequential decode at 2 fps, Tesseract over prepared frames, and the
matching done in Python. No credentials, no upload, nothing billed.

```bash
brew install ffmpeg tesseract
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/smoke_test.py --offline                 # what this machine can do
python scripts/smoke_test.py --offline samples/clip.mp4
streamlit run app.py
```

AWS branches switch on when they are configured, and stay off when they are
not. A missing bucket disables listening; it does not disable the app.

## What it will not do

The rules that cost the most to implement, and matter most:

- **Corroboration gates a number, not confidence.** Tesseract was 97% sure a
  caption read `174 tsp`. It said `1/4th tsp`. A number is published only
  when several distinct frames read it the same way; otherwise it becomes a
  question with the crop attached.
- **No conversions across what nobody stated.** A katori is not 150 ml. Two
  *chammach* is two spoonfuls of unstated size. Five whistles is five
  whistles, never twenty minutes.
- **Repeats stay separate.** Water at 0:27 and water at 1:08 are two
  instructions. Merging by ingredient name deletes a step.
- **"Found nothing" and "could not look" are different answers.** A speech
  job that timed out never becomes "there was no narration".
- **Nothing in the preview becomes a step.** A title card reading *15 Mins*
  is a title, not a cooking time.

## Measured, on the sample clip

`python scripts/score_clip.py samples/sambar_clip.mp4` — a 120 s clip with
music, no subtitle track, and 27 hand-marked captions:

| | result | target |
|---|---|---|
| Captions recovered | 22 / 27 | ≥ 20 |
| Ingredients placed in the right step | 20 / 20 | ≥ 18 |
| Stated quantities published correctly | 14 / 18 | ≥ 14 |
| Published values that were **wrong** | 0 | 0 |
| Output no source supports | 0 | 0 |
| Checkpoint photos that open | 5 / 5 | — |

Four quantities were left open rather than guessed, which is the intended
behaviour and not a shortfall. The reference CSV is read by the scorer only;
nothing under `andaaz/` can see it.

The honest caveats: one clip, English captions, and the preprocessing was
chosen after looking at this footage. It says nothing about Hindi OCR,
code-switched speech, or a noisy kitchen. See `docs/ACCEPTANCE.md` for what
still needs fresh footage.

## Tests

```bash
python -m pytest tests/ -q
```

76 tests, all offline — sockets are blocked at the fixture level, so a test
cannot quietly call out or bill anything. They cover the amount grammar, the
assembly rules, six reconciliation cases from reviewed videos, and a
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
  media.py       ffprobe inspection, fixed-rate decoding, subtitle export
  captions.py    Tesseract over prepared frames, merged into caption cards
  timeline.py    sections, stages, events, questions, recipe projection
  reconcile.py   the decision layer, with no media involved
  pipeline.py    branches that fail independently
app.py           the screen
scripts/         setup, scoring, clipping, preflight
docs/            research, acceptance plan, reference data
```

`docs/` holds the design packet this was built from, including the acceptance
targets above and the reference annotations.
