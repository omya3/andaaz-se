# Andaaz Se

> Your grandmother never wrote the recipe down. She measured by *andaaz*, and
> when words ran out she pointed at the pan. This keeps both.

Record someone cooking while they talk. Andaaz Se turns their running
commentary into a recipe a first-timer can actually follow — without
inventing the precision they never gave.

Built for **WeMakeDevs Winter Hacks 2026**, in collaboration with AWS Builder Center.

---

## What makes it different

Most transcript-to-recipe tools do the easy 80%: speech in, bullet points out.
They fall over on the two things that actually matter in an Indian kitchen.

**1. "Thoda sa" is not a measurement — so we stop pretending it is.**
Every quantity carries what she literally said, our best reading of it, and a
confidence label. A vague quantity becomes an honest range with its basis
shown (`1–2 tbsp · she didn't specify; typical for 500 g carrots`), never a
confident fake number. A recipe that lies is worse than no recipe.

**2. When she points at the pan, we go and get the picture.**
At `"ab aisa dikhna chahiye"` the microphone captures nothing useful — but the
camera already has the answer. We detect those cues, take the timestamp, and
pull that exact frame out of the video into the recipe as a visual checkpoint.
A gesture the mic missed becomes a photo the reader can match against.

**3. She switches language mid-sentence, and that's fine.**
Amazon Transcribe's multi-language identification handles Hindi/English
code-switching and tags each segment, so "thoda sa ghee daalo, then let it
simmer" survives intact.

## Where AWS fits

| Piece | Service |
|---|---|
| Video and audio storage | **Amazon S3** |
| Hindi/English code-switched speech | **Amazon Transcribe** (`IdentifyMultipleLanguages`) |
| Commentary → structured recipe | **Amazon Bedrock** |
| Frame extraction | ffmpeg (local) |

## Setup

```bash
brew install ffmpeg
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # then fill it in
```

You need an S3 bucket and Bedrock model access in the same region.
To see which models your account can actually call:

```bash
python scripts/smoke_test.py --list-models
```

## Run

Preflight — checks credentials, bucket, ffmpeg and Bedrock:

```bash
python scripts/smoke_test.py
```

Full pipeline on one recording:

```bash
python scripts/smoke_test.py samples/dadi.mp4
```

The app:

```bash
streamlit run app.py
```

## Layout

```
andaaz/
  config.py       environment and paths
  models.py       Recipe / Ingredient / Step / Checkpoint
  media.py        ffmpeg: audio extraction, frame grabs
  transcribe.py   S3 upload, Transcribe job, transcript parsing
  extract.py      Bedrock prompt and recipe extraction
  pipeline.py     end to end
app.py            Streamlit front end
scripts/
  smoke_test.py   preflight and single-video run
```
