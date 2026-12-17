#!/usr/bin/env python3
"""Bundle the whole project into one markdown file for outside review.

    python scripts/dump_context.py

Writes PROJECT_DUMP.md: the brief, what is and is not verified, and every
source file in dependency order. Re-run it whenever the code changes.

Never includes .env, credentials, or anything git ignores.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "PROJECT_DUMP.md"

# Dependency order: foundations first, so a reader meets each name before use.
FILES = [
    ("andaaz/config.py", "Settings, and a capability check per branch"),
    ("andaaz/models.py", "The data shapes. The honesty lives here."),
    ("andaaz/lexicon.py", "Ingredient, unit and vagueness vocabulary"),
    ("andaaz/quantities.py", "The amount grammar, and what it refuses"),
    ("andaaz/attach.py", "Which number belongs to which ingredient"),
    ("andaaz/media.py", "ffprobe inspection, fixed-rate decoding, subtitles"),
    ("andaaz/captions.py", "Tesseract over prepared frames, merged into cards"),
    ("andaaz/timeline.py", "Sections, stages, events, questions, projection"),
    ("andaaz/reconcile.py", "The decision layer, with no media in it"),
    ("andaaz/vision.py", "Bedrock: frame windows, and what a model may claim"),
    ("andaaz/validate.py", "The last gate; it can take a published field back"),
    ("andaaz/transcribe.py", "S3 upload + Amazon Transcribe, and the parsing"),
    ("andaaz/extract.py", "Older Bedrock text call, no longer in the pipeline"),
    ("andaaz/pipeline.py", "Branches that fail independently"),
    ("andaaz/fixtures/mock.py", "Canned data so UI work needs no AWS"),
    ("app.py", "Streamlit front end"),
    ("scripts/score_clip.py", "Measures a run against a hand-marked reference"),
    ("scripts/setup_aws.py", "Creates the bucket, writes .env"),
    ("scripts/smoke_test.py", "Preflight checks, offline and cloud"),
    ("scripts/make_clip.py", "Cuts short test clips"),
    ("tests/conftest.py", "Shared setup: sockets are blocked in every test"),
    ("tests/test_quantities.py", "The amount grammar"),
    ("tests/test_timeline.py", "Assembly rules, on synthetic evidence"),
    ("tests/test_reconcile.py", "The six reconciliation cases"),
    ("tests/test_media.py", "Real files, including the silent pour pair"),
    ("tests/test_vision.py", "The vision branch, with a stubbed client"),
    ("tests/test_transcribe.py", "Transcript parsing, on recorded responses"),
]

NEVER = {".env", "credentials", "secrets.toml"}
# Rough shapes of AWS keys and generic secrets. Belt and braces: .env is not
# in FILES at all, but a dump that leaks a key would be unrecoverable.
SECRET = re.compile(
    r"(AKIA[0-9A-Z]{16})|(aws_secret_access_key\s*=\s*\S+)"
    r"|(['\"][A-Za-z0-9/+=]{40}['\"])",
    re.I,
)

HEADER = """\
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
"""


def tracked_tree() -> str:
    try:
        files = subprocess.run(
            ["git", "ls-files"], cwd=ROOT, capture_output=True,
            text=True, check=True).stdout.split()
    except Exception:
        return "(git not available)"
    return "\n".join(sorted(f for f in files if not f.endswith(".gitkeep")))


def main() -> None:
    parts = [HEADER, "## File tree\n\n```\n" + tracked_tree() + "\n```\n"]

    leaked = []
    for rel, blurb in FILES:
        path = ROOT / rel
        if path.name in NEVER:
            continue
        if not path.exists():
            print(f"  skipped (missing): {rel}")
            continue
        body = path.read_text()
        if SECRET.search(body):
            leaked.append(rel)
            continue
        parts.append(f"\n---\n\n## `{rel}`\n\n{blurb}\n\n"
                     f"```python\n{body.rstrip()}\n```\n")

    if leaked:
        print("\n  REFUSING TO WRITE - possible secrets in:")
        for f in leaked:
            print(f"    {f}")
        sys.exit(1)

    OUT.write_text("".join(parts))
    words = len(OUT.read_text().split())
    print(f"\n  wrote {OUT.name}")
    print(f"  {len(FILES)} source files, {OUT.stat().st_size/1024:.0f} KB, "
          f"~{words:,} words (~{int(words*1.4):,} tokens)\n")


if __name__ == "__main__":
    main()
