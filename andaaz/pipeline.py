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
