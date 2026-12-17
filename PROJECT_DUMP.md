# Andaaz Se - complete project dump

This is the full source of a hackathon project, bundled for review.

## What it does

Record someone cooking while they narrate. The project turns their running
commentary into a recipe a beginner can follow, **without inventing the
precision they never gave**.

Two problems it is specifically built to solve:

1. **Vague quantities.** Indian home cooks measure by *andaaz* - "thoda sa
   ghee" (a little ghee). Rather than guessing a number, every quantity
   records what was literally said, a calibrated range, and a confidence
   label: `stated`, `estimated` or `unknown`.
2. **Gestures the microphone misses.** When she says *"ab aisa dikhna
   chahiye"* ("now it should look like this") and points at the pan, the
   audio carries nothing useful. The project detects these cues, takes the
   timestamp, and extracts that exact video frame into the recipe as a
   visual checkpoint.

A third wrinkle: she switches between Hindi and English mid-sentence
(code-switching), handled with Amazon Transcribe's multi-language
identification.

## Context and constraints

- Built for WeMakeDevs **Winter Hacks 2026**, in collaboration with AWS
  Builder Center. Four days: 17-20 December 2026.
- Team of three students. Submission is a repo, a writeup and a demo video
  under three minutes. There is **no live demo** - the video is what judges see.
- Judging: idea and impact, built on AWS (mandatory), design and usability,
  execution ("one feature that runs beats five that almost do"), demo video.
- Stack chosen because the team has Python but no Node and ~3 days:
  Python 3.11, boto3, Streamlit, ffmpeg.

## Architecture

Seven stages. Four run locally, three on AWS.

| # | Stage | Where | Output | Status |
|---|-------|-------|--------|--------|
| 1 | Config guard | local | pass/fail | verified |
| 2 | Extract audio (ffmpeg) | local | 16 kHz mono WAV | verified |
| 3 | Upload | **S3** | `s3://...` | **NEVER RUN** |
| 4 | Speech to text | **Transcribe** | transcript JSON | **NEVER RUN** |
| 5a | Flatten to segments | local | timestamped lines | verified |
| 5b | Segments to recipe | **Bedrock** | `Recipe` object | **NEVER RUN** |
| 6 | Grab frames (ffmpeg) | local | JPEGs | verified |
| 7 | Render | local | Streamlit page | verified |

Layering, dependencies pointing one way only:

    entry points   app.py, scripts/*
    orchestration  pipeline.py     <- the only file that knows the order
    services       media.py, transcribe.py, extract.py
    foundation     models.py, config.py

`media.py` does not know `transcribe.py` exists. `extract.py` does not know
where its segments came from.

## Honest status

**The three AWS stages have never executed.** There were no AWS credentials
on the development machine. That code is written from the API documentation
and is unverified.

Verified by actually running it: ffmpeg audio extraction (correct format
confirmed with ffprobe), frame extraction at arbitrary timestamps, both
transcript-parsing paths against realistic payloads, JSON extraction
including fenced output, and UI rendering in light and dark mode.

## Useful review questions

- Does `transcribe.py` use the Transcribe API correctly, especially
  `IdentifyMultipleLanguages` with `LanguageOptions`? Is the transcript
  parsing right for that response shape?
- Is the `bedrock-runtime` `converse` call in `extract.py` correct?
- Does the prompt in `extract.py` actually enforce its three rules, or are
  there ways a model would still invent a confident quantity?
- Where would this break on a real 15-minute video with background noise?
- What fails if Transcribe returns partial or low-confidence output?
- Is the error handling right - what should crash, what should degrade?

---
## File tree

```
.env.example
.gitignore
.streamlit/config.toml
PLAN.md
README.md
andaaz/__init__.py
andaaz/config.py
andaaz/extract.py
andaaz/fixtures/__init__.py
andaaz/fixtures/mock.py
andaaz/media.py
andaaz/models.py
andaaz/pipeline.py
andaaz/transcribe.py
app.py
requirements.txt
scripts/make_clip.py
scripts/setup_aws.py
scripts/smoke_test.py
```

---

## `andaaz/config.py`

Settings loaded from .env

```python
"""Central config. Everything is read from the environment (see .env.example)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
BUCKET = os.getenv("ANDAAZ_BUCKET", "")
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "")
LANGUAGES = [s.strip() for s in os.getenv("ANDAAZ_LANGUAGES", "hi-IN,en-IN").split(",") if s.strip()]

SAMPLES_DIR = ROOT / "samples"
OUT_DIR = ROOT / "out"
OUT_DIR.mkdir(exist_ok=True)


def require(name: str, value: str) -> str:
    if not value:
        raise RuntimeError(
            f"{name} is not set. Run `aws configure`, then "
            f"`python scripts/setup_aws.py` to create the bucket and write .env."
        )
    return value


def missing() -> list[str]:
    """What is still unconfigured. Checked before any slow work starts."""
    gaps = []
    if not BUCKET:
        gaps.append("ANDAAZ_BUCKET")
    if not BEDROCK_MODEL_ID:
        gaps.append("BEDROCK_MODEL_ID")
    return gaps
```

---

## `andaaz/models.py`

The data shapes. The honesty lives here.

```python
"""The recipe schema.

The whole point of this project is honesty about what dadi actually said,
so every quantity carries its original phrase and a confidence level.
"""
from dataclasses import dataclass, field, asdict
from typing import Literal, Optional

Confidence = Literal["stated", "estimated", "unknown"]


@dataclass
class Ingredient:
    name: str
    # What she literally said, e.g. "thoda sa" or "do chammach".
    said: str
    # Our best rendering. None when we genuinely cannot say.
    amount: Optional[str] = None
    confidence: Confidence = "unknown"
    # Why we estimated what we did. Shown in the UI, never hidden.
    note: str = ""

    @property
    def is_vague(self) -> bool:
        return self.confidence != "stated"


@dataclass
class Checkpoint:
    """A moment where she pointed at the pan instead of describing it.

    This is the feature that makes the project worth building: we pull the
    actual video frame at `t_seconds` so the reader can see what she meant.
    """
    t_seconds: float
    # Her words that triggered it, e.g. "ab aisa dikhna chahiye".
    cue: str
    # What the reader should be looking for.
    look_for: str
    image_path: Optional[str] = None


@dataclass
class Step:
    number: int
    instruction: str
    t_seconds: float
    checkpoints: list[Checkpoint] = field(default_factory=list)


@dataclass
class Recipe:
    title: str
    serves: str = ""
    ingredients: list[Ingredient] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    source_video: str = ""
    transcript_language_mix: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def vague_count(self) -> int:
        return sum(1 for i in self.ingredients if i.is_vague)

    @property
    def checkpoint_count(self) -> int:
        return sum(len(s.checkpoints) for s in self.steps)
```

---

## `andaaz/media.py`

ffmpeg: audio extraction and frame grabs

```python
"""ffmpeg wrappers: pull the audio out, and grab frames at the moments that matter."""
import json
import shutil
import subprocess
from pathlib import Path


class FFmpegMissing(RuntimeError):
    pass


def _require_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise FFmpegMissing("ffmpeg not found. Install it with:  brew install ffmpeg")


def duration_seconds(video: Path) -> float:
    _require_ffmpeg()
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_format", str(video)],
        capture_output=True, text=True, check=True,
    )
    return float(json.loads(out.stdout)["format"]["duration"])


def extract_audio(video: Path, dest: Path) -> Path:
    """Transcribe is happiest with 16 kHz mono PCM, and it keeps the upload small."""
    _require_ffmpeg()
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(video),
         "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dest)],
        check=True, capture_output=True,
    )
    return dest


def extract_frame(video: Path, t_seconds: float, dest: Path) -> Path:
    """Grab a single frame.

    This is the heart of the project. When she says "ab aisa dikhna chahiye"
    and waves at the kadhai, the microphone gets nothing useful - but the
    camera already captured the answer. We just have to go and get it.
    """
    _require_ffmpeg()
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        # -ss before -i seeks fast; -frames:v 1 takes exactly one picture.
        ["ffmpeg", "-y", "-ss", f"{max(t_seconds, 0):.2f}", "-i", str(video),
         "-frames:v", "1", "-q:v", "2", str(dest)],
        check=True, capture_output=True,
    )
    return dest


def make_clip(video: Path, dest: Path, start: float = 0.0,
              duration: float = 120.0, shrink: bool = True) -> Path:
    """Cut a short, smaller test clip.

    Transcribe bills by the minute and uploads take time, so iterate on a
    two minute cut rather than the whole video. `shrink` drops it to 720p,
    which is plenty for pulling checkpoint frames.
    """
    _require_ffmpeg()
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-ss", f"{start:.2f}", "-i", str(video),
           "-t", f"{duration:.2f}"]
    if shrink:
        cmd += ["-vf", "scale=-2:720", "-c:v", "libx264", "-crf", "26",
                "-preset", "veryfast"]
    else:
        cmd += ["-c:v", "copy"]
    cmd += ["-c:a", "aac", "-b:a", "128k", str(dest)]
    subprocess.run(cmd, check=True, capture_output=True)
    return dest
```

---

## `andaaz/transcribe.py`

S3 upload + Amazon Transcribe

```python
"""S3 upload + Amazon Transcribe with multi-language identification.

Dadi code-switches constantly ("thoda sa ghee daalo, then let it simmer").
Transcribe's IdentifyMultipleLanguages handles exactly that case and tags
each segment with the language it was spoken in.
"""
import json
import time
import urllib.request
import uuid
from pathlib import Path

import boto3

from . import config


def _s3():
    return boto3.client("s3", region_name=config.AWS_REGION)


def _transcribe():
    return boto3.client("transcribe", region_name=config.AWS_REGION)


def upload(path: Path, key: str) -> str:
    bucket = config.require("ANDAAZ_BUCKET", config.BUCKET)
    _s3().upload_file(str(path), bucket, key)
    return f"s3://{bucket}/{key}"


def start_job(media_uri: str, job_name: str | None = None) -> str:
    job_name = job_name or f"andaaz-{uuid.uuid4().hex[:10]}"
    _transcribe().start_transcription_job(
        TranscriptionJobName=job_name,
        Media={"MediaFileUri": media_uri},
        MediaFormat="wav",
        # The key setting: let it switch between Hindi and Indian English
        # mid-sentence instead of forcing one language on the whole file.
        IdentifyMultipleLanguages=True,
        LanguageOptions=config.LANGUAGES,
        Settings={"ShowSpeakerLabels": False},
    )
    return job_name


def wait(job_name: str, timeout: int = 900, poll: int = 5) -> dict:
    client = _transcribe()
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get_transcription_job(TranscriptionJobName=job_name)
        info = job["TranscriptionJob"]
        status = info["TranscriptionJobStatus"]
        if status == "COMPLETED":
            return info
        if status == "FAILED":
            raise RuntimeError(f"Transcribe failed: {info.get('FailureReason')}")
        time.sleep(poll)
    raise TimeoutError(f"Transcribe job {job_name} still running after {timeout}s")


def fetch_transcript(info: dict) -> dict:
    url = info["Transcript"]["TranscriptFileUri"]
    with urllib.request.urlopen(url) as r:  # noqa: S310 - presigned AWS URL
        return json.loads(r.read())


def to_segments(transcript: dict) -> list[dict]:
    """Flatten Transcribe output into timestamped lines we can feed the model.

    Returns: [{"start": 12.4, "end": 18.9, "text": "...", "lang": "hi-IN"}, ...]
    """
    results = transcript.get("results", {})

    # Multi-language jobs give us pre-split audio_segments. Use them when present.
    audio_segments = results.get("audio_segments")
    if audio_segments:
        return [
            {
                "start": float(seg["start_time"]),
                "end": float(seg["end_time"]),
                "text": seg["transcript"].strip(),
                "lang": seg.get("language_code", ""),
            }
            for seg in audio_segments
            if seg.get("transcript", "").strip()
        ]

    # Fallback: stitch word-level items into ~15 second lines.
    segments, buf, start = [], [], None
    for item in results.get("items", []):
        if item["type"] == "pronunciation":
            t = float(item["start_time"])
            if start is None:
                start = t
            buf.append(item["alternatives"][0]["content"])
            if t - start > 15:
                segments.append({"start": start, "end": t,
                                 "text": " ".join(buf), "lang": ""})
                buf, start = [], None
        elif buf:
            buf[-1] += item["alternatives"][0]["content"]
    if buf and start is not None:
        segments.append({"start": start, "end": start + 15,
                         "text": " ".join(buf), "lang": ""})
    return segments


def language_mix(segments: list[dict]) -> str:
    counts: dict[str, int] = {}
    for s in segments:
        if s["lang"]:
            counts[s["lang"]] = counts.get(s["lang"], 0) + 1
    if not counts:
        return ""
    total = sum(counts.values())
    return ", ".join(
        f"{lang} {round(100 * n / total)}%"
        for lang, n in sorted(counts.items(), key=lambda kv: -kv[1])
    )
```

---

## `andaaz/extract.py`

Amazon Bedrock: transcript to structured recipe

```python
"""Turn a timestamped transcript into a structured, honest recipe.

Design rule for this whole file: we would rather say "she didn't specify"
than print a confident wrong number. A recipe that lies is worse than no
recipe, and the honesty is the thing judges will remember.
"""
import json
import re

import boto3

from . import config
from .models import Checkpoint, Ingredient, Recipe, Step

SYSTEM_PROMPT = """\
You are helping preserve a family recipe. The transcript below is an elderly \
Indian home cook narrating while she cooks. She switches between Hindi and \
English, she rarely gives exact measurements, and she often points at the pan \
instead of describing it.

Your job is to turn her commentary into a recipe a first-timer can follow, \
WITHOUT inventing precision she never gave.

Three rules you must not break:

1. QUANTITIES. For every ingredient, record what she literally said in `said`.
   - If she gave a real measure ("do chammach", "ek cup"), set confidence
     "stated" and put the converted amount in `amount`.
   - If she was vague ("thoda sa", "andaaz se", "zaroorat ke hisaab se"), set
     confidence "estimated", put a sensible RANGE in `amount` (e.g. "1-2 tbsp"),
     and in `note` explain the basis, e.g. "she didn't specify; typical for
     500 g carrots". Never present an estimate as if she said it.
   - If you genuinely cannot tell, set confidence "unknown" and amount null.

2. VISUAL CHECKPOINTS. She will say things like "ab aisa dikhna chahiye",
   "is tarah", "dekho", "jab tak aise na ho jaye", "bas itna". These are
   moments where the information is in what she is SHOWING, not saying.
   For each one, emit a checkpoint with the timestamp, her exact cue, and
   `look_for`: what a beginner should be checking at that moment.
   Be generous here - these are the most valuable part of the recipe.

3. STEPS. Keep her order. Each step gets the timestamp where it begins, so
   the reader can jump back to that point in the video.

Return ONLY valid JSON matching this shape, no prose, no markdown fence:

{
  "title": "string, the dish name",
  "serves": "string, e.g. '4 people' or '' if she never said",
  "ingredients": [
    {"name": "...", "said": "...", "amount": "..." or null,
     "confidence": "stated"|"estimated"|"unknown", "note": "..."}
  ],
  "steps": [
    {"number": 1, "instruction": "...", "t_seconds": 12.4,
     "checkpoints": [
       {"t_seconds": 18.0, "cue": "ab aisa dikhna chahiye",
        "look_for": "carrots should have darkened and released their water"}
     ]}
  ]
}
"""


def _client():
    return boto3.client("bedrock-runtime", region_name=config.AWS_REGION)


def _format_transcript(segments: list[dict]) -> str:
    lines = []
    for s in segments:
        lang = f" [{s['lang']}]" if s.get("lang") else ""
        lines.append(f"[{s['start']:.1f}s]{lang} {s['text']}")
    return "\n".join(lines)


def _parse_json(text: str) -> dict:
    """Models sometimes wrap JSON in a fence despite being told not to."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"No JSON object in model output:\n{text[:500]}")
    return json.loads(text[start : end + 1])


def extract_recipe(segments: list[dict], source_video: str = "") -> Recipe:
    model_id = config.require("BEDROCK_MODEL_ID", config.BEDROCK_MODEL_ID)

    response = _client().converse(
        modelId=model_id,
        system=[{"text": SYSTEM_PROMPT}],
        messages=[{"role": "user", "content": [{"text": _format_transcript(segments)}]}],
        inferenceConfig={"maxTokens": 4096, "temperature": 0.2},
    )
    raw = response["output"]["message"]["content"][0]["text"]
    data = _parse_json(raw)

    ingredients = [
        Ingredient(
            name=i.get("name", ""),
            said=i.get("said", ""),
            amount=i.get("amount"),
            confidence=i.get("confidence", "unknown"),
            note=i.get("note", ""),
        )
        for i in data.get("ingredients", [])
    ]

    steps = []
    for s in data.get("steps", []):
        checkpoints = [
            Checkpoint(
                t_seconds=float(c.get("t_seconds", 0)),
                cue=c.get("cue", ""),
                look_for=c.get("look_for", ""),
            )
            for c in s.get("checkpoints", [])
        ]
        steps.append(
            Step(
                number=int(s.get("number", len(steps) + 1)),
                instruction=s.get("instruction", ""),
                t_seconds=float(s.get("t_seconds", 0)),
                checkpoints=checkpoints,
            )
        )

    return Recipe(
        title=data.get("title", "Untitled"),
        serves=data.get("serves", ""),
        ingredients=ingredients,
        steps=steps,
        source_video=source_video,
    )
```

---

## `andaaz/pipeline.py`

Orchestration. The only file that knows the order.

```python
"""End to end: a video of dadi cooking goes in, a followable recipe comes out."""
import json
import uuid
from pathlib import Path
from typing import Callable

from . import config, extract, media, transcribe
from .models import Recipe

Progress = Callable[[str], None]


def _noop(msg: str) -> None:
    pass


def run(video: Path, on_progress: Progress = _noop) -> Recipe:
    # Check config BEFORE doing slow work. Extracting audio from a 150 MB
    # video and only then discovering the bucket is unset wastes a minute.
    gaps = config.missing()
    if gaps:
        raise RuntimeError(
            f"Not configured yet: {', '.join(gaps)}. Run `aws configure`, then "
            f"`python scripts/setup_aws.py`."
        )

    run_id = uuid.uuid4().hex[:8]
    workdir = config.OUT_DIR / run_id
    workdir.mkdir(parents=True, exist_ok=True)

    on_progress("Pulling the audio out of the video")
    audio = media.extract_audio(video, workdir / "audio.wav")

    on_progress("Uploading to S3")
    uri = transcribe.upload(audio, f"uploads/{run_id}/audio.wav")

    on_progress("Transcribing - this is the slow part, usually 1-3 minutes")
    job = transcribe.start_job(uri)
    info = transcribe.wait(job)
    raw = transcribe.fetch_transcript(info)
    (workdir / "transcript.json").write_text(json.dumps(raw, indent=2))

    segments = transcribe.to_segments(raw)
    if not segments:
        raise RuntimeError(
            "Transcribe returned nothing usable. Usually means the audio is too "
            "noisy or too quiet - try a clip-on mic and record again."
        )
    on_progress(f"Got {len(segments)} spoken segments")

    on_progress("Reading her commentary into a recipe")
    recipe = extract.extract_recipe(segments, source_video=str(video))
    recipe.transcript_language_mix = transcribe.language_mix(segments)

    on_progress(f"Grabbing {recipe.checkpoint_count} frames she pointed at")
    for step in recipe.steps:
        for idx, cp in enumerate(step.checkpoints):
            dest = workdir / f"step{step.number}_cp{idx}.jpg"
            try:
                media.extract_frame(video, cp.t_seconds, dest)
                cp.image_path = str(dest)
            except Exception as exc:  # a missing frame must not kill the run
                on_progress(f"  could not grab frame at {cp.t_seconds:.1f}s: {exc}")

    (workdir / "recipe.json").write_text(
        json.dumps(recipe.to_dict(), indent=2, ensure_ascii=False)
    )
    on_progress(f"Done. Everything saved in {workdir}")
    return recipe
```

---

## `andaaz/fixtures/mock.py`

Canned data so UI work needs no AWS

```python
"""A realistic stand-in for a real run.

Lets whoever is building the front end work at full speed while the AWS side
is still being wired up. Shaped exactly like real output, vague quantities
and visual cues included.
"""
from ..models import Checkpoint, Ingredient, Recipe, Step

# What Transcribe would hand back for a Hindi/English code-switched clip.
SEGMENTS = [
    {"start": 2.1, "end": 7.4, "lang": "hi-IN",
     "text": "haan toh aaj hum gajar ka halwa banayenge"},
    {"start": 7.9, "end": 14.2, "lang": "hi-IN",
     "text": "aadha kilo gajar hai, isko kaddukas kar lo"},
    {"start": 15.0, "end": 21.6, "lang": "hi-IN",
     "text": "ab kadhai mein thoda sa ghee daalo, zyada nahi"},
    {"start": 22.3, "end": 29.8, "lang": "en-IN",
     "text": "now let it cook on low flame, keep stirring"},
    {"start": 31.2, "end": 38.5, "lang": "hi-IN",
     "text": "dekho, ab aisa dikhna chahiye, rang badal gaya hai"},
    {"start": 39.1, "end": 46.0, "lang": "hi-IN",
     "text": "ab doodh daalo, ek litre, aur isko pakne do"},
    {"start": 47.2, "end": 55.3, "lang": "hi-IN",
     "text": "cheeni andaaz se daalni hai, apne hisaab se"},
    {"start": 56.0, "end": 63.4, "lang": "hi-IN",
     "text": "jab tak aise gaadha na ho jaye tab tak chalate raho"},
]


def recipe() -> Recipe:
    return Recipe(
        title="Gajar ka Halwa",
        serves="4 people",
        transcript_language_mix="hi-IN 88%, en-IN 12%",
        source_video="samples/dadi-demo.mp4",
        ingredients=[
            Ingredient(name="Carrots, grated", said="aadha kilo gajar",
                       amount="500 g", confidence="stated"),
            Ingredient(
                name="Ghee", said="thoda sa ghee, zyada nahi",
                amount="1-2 tbsp", confidence="estimated",
                note="She didn't specify. This is typical for 500 g of carrots, "
                     "and she explicitly said not too much."),
            Ingredient(name="Full-fat milk", said="ek litre doodh",
                       amount="1 litre", confidence="stated"),
            Ingredient(
                name="Sugar", said="cheeni andaaz se, apne hisaab se",
                amount="4-6 tbsp", confidence="estimated",
                note="She left this to taste on purpose. Start at 4 tbsp and "
                     "adjust once the milk has reduced."),
            Ingredient(name="Cardamom", said="", amount=None,
                       confidence="unknown",
                       note="She adds it in the video but never names a quantity."),
        ],
        steps=[
            Step(number=1, t_seconds=7.9,
                 instruction="Grate 500 g of carrots."),
            Step(number=2, t_seconds=15.0,
                 instruction="Heat ghee in a kadhai and add the grated carrots."),
            Step(number=3, t_seconds=22.3,
                 instruction="Cook on a low flame, stirring, until the carrots "
                             "darken and release their water.",
                 checkpoints=[Checkpoint(
                     t_seconds=33.0, cue="dekho, ab aisa dikhna chahiye",
                     look_for="Carrots have deepened to a darker orange and "
                              "the pan looks wet, not dry.")]),
            Step(number=4, t_seconds=39.1,
                 instruction="Pour in 1 litre of milk and let it cook down."),
            Step(number=5, t_seconds=47.2,
                 instruction="Add sugar to taste and keep stirring.",
                 checkpoints=[Checkpoint(
                     t_seconds=58.0, cue="jab tak aise gaadha na ho jaye",
                     look_for="Mixture pulls away from the sides of the pan "
                              "and holds its shape briefly when you drag the "
                              "spoon through it.")]),
        ],
    )
```

---

## `app.py`

Streamlit front end

```python
"""Andaaz Se - Streamlit front end.

Judging criterion 3 is design and usability, so this is not an afterthought.
The one idea the UI has to land: you can always tell what dadi actually said
apart from what we worked out on her behalf.
"""
import json
import tempfile
from pathlib import Path

import streamlit as st

from andaaz import config, pipeline
from andaaz.fixtures import mock
from andaaz.models import Recipe

st.set_page_config(page_title="Andaaz Se", page_icon="🥘", layout="centered")

st.markdown("""
<style>
  .block-container {max-width: 820px; padding-top: 2.5rem;}
  h1 {letter-spacing: -0.02em;}
  .tagline {color:#6b7280; font-size:1.05rem; margin-top:-0.6rem;}
  .pill {display:inline-block; padding:2px 10px; border-radius:999px;
         font-size:0.72rem; font-weight:600; letter-spacing:0.03em;}
  .stated   {background:#dcfce7; color:#166534;}
  .estimated{background:#fef3c7; color:#92400e;}
  .unknown  {background:#f3f4f6; color:#4b5563;}
  .said {color:#6b7280; font-style:italic;}
  .note {color:#92400e; font-size:0.85rem;}
  /* Explicit text colour: this block has a fixed light background, so it
     must not inherit a light font colour from a dark theme. */
  .cue  {background:#eff6ff; border-left:3px solid #3b82f6; color:#1e3a8a;
         padding:0.6rem 0.9rem; border-radius:0 6px 6px 0; margin:0.5rem 0;}
  .cue b {color:#1e3a8a;}
  .step-t {color:#9ca3af; font-size:0.8rem; font-variant-numeric:tabular-nums;}
</style>
""", unsafe_allow_html=True)

st.title("Andaaz Se")
st.markdown(
    '<p class="tagline">Your grandmother never wrote the recipe down. '
    'She measured by andaaz, and she pointed at the pan. '
    'This keeps both.</p>',
    unsafe_allow_html=True,
)
st.divider()


def render(recipe: Recipe) -> None:
    st.header(recipe.title)
    meta = []
    if recipe.serves:
        meta.append(recipe.serves)
    if recipe.transcript_language_mix:
        meta.append(recipe.transcript_language_mix)
    if meta:
        st.caption(" · ".join(meta))

    if recipe.vague_count:
        st.info(
            f"**{recipe.vague_count} of {len(recipe.ingredients)} quantities "
            f"were never stated.** She cooked by andaaz. We've put ranges where "
            f"we can and marked every one, rather than guessing a number and "
            f"presenting it as hers."
        )

    st.subheader("Ingredients")
    for ing in recipe.ingredients:
        amount = ing.amount or "not specified"
        st.markdown(
            f'**{amount}** — {ing.name}  '
            f'<span class="pill {ing.confidence}">{ing.confidence}</span>',
            unsafe_allow_html=True,
        )
        if ing.said:
            st.markdown(f'<span class="said">she said: "{ing.said}"</span>',
                        unsafe_allow_html=True)
        if ing.note and ing.confidence != "stated":
            st.markdown(f'<span class="note">{ing.note}</span>',
                        unsafe_allow_html=True)
        st.write("")

    st.subheader("Method")
    if recipe.checkpoint_count:
        st.caption(
            f"{recipe.checkpoint_count} moments where she showed instead of told. "
            f"We pulled those frames out of the video."
        )

    for step in recipe.steps:
        mins, secs = divmod(int(step.t_seconds), 60)
        st.markdown(
            f'**{step.number}.** {step.instruction} '
            f'<span class="step-t">{mins}:{secs:02d}</span>',
            unsafe_allow_html=True,
        )
        for cp in step.checkpoints:
            st.markdown(
                f'<div class="cue">She said <b>"{cp.cue}"</b><br>'
                f'Look for: {cp.look_for}</div>',
                unsafe_allow_html=True,
            )
            if cp.image_path and Path(cp.image_path).exists():
                m, s = divmod(int(cp.t_seconds), 60)
                st.image(cp.image_path,
                         caption=f"What she was pointing at, at {m}:{s:02d}")
        st.write("")

    st.download_button(
        "Download recipe as JSON",
        json.dumps(recipe.to_dict(), indent=2, ensure_ascii=False),
        file_name=f"{recipe.title.lower().replace(' ', '-')}.json",
        mime="application/json",
    )


with st.sidebar:
    st.subheader("Demo mode")
    st.caption(
        "Loads a canned recipe so the interface can be worked on without "
        "AWS credentials or a long transcription wait."
    )
    if st.button("Load demo recipe"):
        st.session_state["recipe"] = mock.recipe()

_gaps = config.missing()
if _gaps:
    st.warning(
        f"**AWS isn't configured yet** — missing `{'`, `'.join(_gaps)}`. "
        "Uploads will fail until it is. Run `aws configure`, then "
        "`python scripts/setup_aws.py`.\n\n"
        "Demo mode in the sidebar works without any of this."
    )

uploaded = st.file_uploader(
    "Upload a recording of someone cooking and talking",
    type=["mp4", "mov", "m4v", "mkv"],
    disabled=bool(_gaps),
)

if uploaded and st.button("Make the recipe", type="primary"):
    suffix = Path(uploaded.name).suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded.getbuffer())
        video_path = Path(tmp.name)

    status = st.status("Working through the video", expanded=True)
    try:
        recipe = pipeline.run(video_path,
                              on_progress=lambda m: status.write(m))
        status.update(label="Recipe ready", state="complete", expanded=False)
        st.session_state["recipe"] = recipe
    except Exception as exc:
        status.update(label="Something broke", state="error")
        st.error(f"{type(exc).__name__}: {exc}")

if "recipe" in st.session_state:
    st.divider()
    render(st.session_state["recipe"])
```

---

## `scripts/setup_aws.py`

Creates the bucket, writes .env

```python
#!/usr/bin/env python3
"""One-shot AWS setup. Run this AFTER `aws configure`.

Creates the S3 bucket, writes .env, and reports which Bedrock models your
account can actually call.

    python scripts/setup_aws.py
    python scripts/setup_aws.py --bucket my-own-name --region ap-south-1
"""
import argparse
import random
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import boto3
from botocore.exceptions import ClientError, NoCredentialsError

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"


def fail(msg: str) -> None:
    print(f"\n  {msg}\n")
    sys.exit(1)


def identity(region: str) -> dict:
    try:
        return boto3.client("sts", region_name=region).get_caller_identity()
    except NoCredentialsError:
        fail("No AWS credentials found. Run `aws configure` first.")
    except ClientError as exc:
        fail(f"Credentials are set but rejected: {exc}")


def ensure_bucket(name: str, region: str) -> str:
    s3 = boto3.client("s3", region_name=region)
    try:
        s3.head_bucket(Bucket=name)
        print(f"  bucket already exists: {name}")
        return name
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        if code not in ("404", "NoSuchBucket", "403"):
            fail(f"Could not check bucket {name}: {exc}")
        if code == "403":
            fail(f"Bucket name {name} is taken by someone else. "
                 f"Re-run with --bucket <something-unique>.")

    kwargs = {"Bucket": name}
    # us-east-1 is the one region that rejects an explicit LocationConstraint.
    if region != "us-east-1":
        kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
    try:
        s3.create_bucket(**kwargs)
    except ClientError as exc:
        fail(f"Could not create bucket: {exc}")

    # Nothing here is meant to be public. Lock it down explicitly.
    s3.put_public_access_block(
        Bucket=name,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True, "IgnorePublicAcls": True,
            "BlockPublicPolicy": True, "RestrictPublicBuckets": True,
        },
    )
    print(f"  created bucket: {name}  (public access blocked)")
    return name


def text_models(region: str) -> list[str]:
    try:
        client = boto3.client("bedrock", region_name=region)
        return [
            m["modelId"] for m in client.list_foundation_models()["modelSummaries"]
            if "TEXT" in m.get("outputModalities", [])
            and "ON_DEMAND" in m.get("inferenceTypesSupported", [])
        ]
    except ClientError as exc:
        print(f"  could not list Bedrock models: {exc}")
        return []


def write_env(bucket: str, region: str, model: str) -> None:
    body = (
        f"AWS_REGION={region}\n"
        f"ANDAAZ_BUCKET={bucket}\n"
        f"BEDROCK_MODEL_ID={model}\n"
        f"ANDAAZ_LANGUAGES=hi-IN,en-IN\n"
    )
    ENV.write_text(body)
    print(f"\n  wrote {ENV}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", default="ap-south-1")
    ap.add_argument("--bucket", default=None)
    args = ap.parse_args()

    print("\nAndaaz Se - AWS setup\n")

    ident = identity(args.region)
    print(f"  account: {ident['Account']}")
    print(f"  arn:     {ident['Arn']}")

    suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    bucket = args.bucket or f"andaaz-se-{suffix}"
    bucket = ensure_bucket(bucket, args.region)

    models = text_models(args.region)
    chosen = ""
    if models:
        # Prefer a Claude model if one is available, else take the first.
        claude = [m for m in models if "anthropic" in m.lower()]
        chosen = (claude or models)[0]
        print(f"\n  {len(models)} on-demand text models visible")
        print(f"  picked: {chosen}")
        if len(models) > 1:
            print("  others:")
            for m in models[:12]:
                if m != chosen:
                    print(f"    {m}")
    else:
        print("\n  No Bedrock models visible yet.")
        print("  Open the Bedrock console -> Model access -> enable a text model,")
        print("  then re-run this script. Approval is usually quick but not instant.")

    write_env(bucket, args.region, chosen)

    print("\n  Next:")
    print("    python scripts/smoke_test.py")
    if not chosen:
        print("    (will fail on Bedrock until you enable model access)")
    print()


if __name__ == "__main__":
    main()
```

---

## `scripts/smoke_test.py`

Preflight checks and a single-video run

```python
#!/usr/bin/env python3
"""Go/no-go check. Run this BEFORE committing the weekend to this idea.

    python scripts/smoke_test.py --list-models
    python scripts/smoke_test.py samples/dadi.mp4

It verifies, in order: credentials, the bucket, ffmpeg, Bedrock access, and
finally whether Transcribe can actually understand your recording. That last
one is the real question.
"""
import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import boto3  # noqa: E402
from botocore.exceptions import ClientError, NoCredentialsError  # noqa: E402

from andaaz import config, pipeline, transcribe  # noqa: E402


def check(label: str, fn):
    try:
        detail = fn()
        print(f"  PASS  {label}" + (f" - {detail}" if detail else ""))
        return True
    except Exception as exc:
        print(f"  FAIL  {label}\n        {type(exc).__name__}: {exc}")
        return False


def list_models():
    client = boto3.client("bedrock", region_name=config.AWS_REGION)
    models = client.list_foundation_models()["modelSummaries"]
    print(f"\nModels visible in {config.AWS_REGION}:\n")
    for m in models:
        if "TEXT" in m.get("outputModalities", []):
            print(f"  {m['modelId']}")
    print(
        "\nPaste one into BEDROCK_MODEL_ID in .env.\n"
        "If this list is empty or the model errors at call time, you still need to\n"
        "request model access in the Bedrock console - that can take a few minutes.\n"
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video", nargs="?", help="a short test recording")
    ap.add_argument("--list-models", action="store_true")
    args = ap.parse_args()

    if args.list_models:
        list_models()
        return

    print("\nAndaaz Se - preflight\n")
    ok = True
    ok &= check("AWS credentials", lambda: boto3.client(
        "sts", region_name=config.AWS_REGION).get_caller_identity()["Account"])
    ok &= check("S3 bucket reachable", lambda: (
        boto3.client("s3", region_name=config.AWS_REGION)
        .head_bucket(Bucket=config.require("ANDAAZ_BUCKET", config.BUCKET))
        and config.BUCKET))
    ok &= check("ffmpeg installed", lambda: shutil.which("ffmpeg") or
                (_ for _ in ()).throw(RuntimeError("brew install ffmpeg")))
    ok &= check("Bedrock model configured", lambda: config.require(
        "BEDROCK_MODEL_ID", config.BEDROCK_MODEL_ID))

    if not ok:
        print("\nFix the failures above before going further.\n")
        sys.exit(1)

    if not args.video:
        print("\nPreflight passed. Now run it on a real recording:\n"
              "  python scripts/smoke_test.py samples/dadi.mp4\n")
        return

    video = Path(args.video)
    if not video.exists():
        print(f"\nNo such file: {video}\n")
        sys.exit(1)

    print(f"\nRunning the full pipeline on {video.name}\n")
    recipe = pipeline.run(video, on_progress=lambda m: print(f"  {m}"))

    print(f"\n--- {recipe.title} ---")
    print(f"Language mix: {recipe.transcript_language_mix or 'n/a'}")
    print(f"Ingredients:  {len(recipe.ingredients)} "
          f"({recipe.vague_count} vague)")
    print(f"Steps:        {len(recipe.steps)}")
    print(f"Checkpoints:  {recipe.checkpoint_count}\n")
    print("Judge the TRANSCRIPT quality, not the recipe. If her words came")
    print("through readable, this idea works. If not, use a clip-on mic and")
    print("record again before you decide to switch ideas.\n")


if __name__ == "__main__":
    main()
```

---

## `scripts/make_clip.py`

Cuts short test clips

```python
#!/usr/bin/env python3
"""Cut a short test clip so you are not re-uploading a whole video each run.

    python scripts/make_clip.py big.mp4                      # first 2 min
    python scripts/make_clip.py big.mp4 --start 90 --dur 120 # from 1:30
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from andaaz import media  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--dur", type=float, default=120.0)
    ap.add_argument("--out", default=None)
    ap.add_argument("--full-res", action="store_true")
    args = ap.parse_args()

    src = Path(args.video)
    if not src.exists():
        sys.exit(f"No such file: {src}")

    dest = Path(args.out) if args.out else Path("samples") / f"{src.stem[:40]}_clip.mp4"
    before = src.stat().st_size / 1e6
    print(f"\n  source: {src.name}  ({before:.0f} MB)")
    print(f"  cutting {args.dur:.0f}s from {args.start:.0f}s"
          + ("" if args.full_res else ", scaling to 720p"))

    out = media.make_clip(src, dest, args.start, args.dur,
                          shrink=not args.full_res)
    after = out.stat().st_size / 1e6
    print(f"  wrote:  {out}  ({after:.1f} MB, {before/max(after,0.01):.0f}x smaller)\n")


if __name__ == "__main__":
    main()
```
