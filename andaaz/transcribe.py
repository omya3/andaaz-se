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
