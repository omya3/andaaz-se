"""Listening, when there is something to listen to.

Amazon Transcribe with IdentifyMultipleLanguages, because the recordings this
is built for switch language mid-sentence - "thoda sa ghee daalo, then let it
simmer" is one instruction in two languages, and forcing one language on the
whole file loses half of it.

The parsing here is the part that matters, and it is where the first version
was wrong. It padded the last line to a fabricated fifteen-second end time,
which put a confident timestamp on a moment nobody had measured. Word times
come from the service; where they do not exist, the time is null and stays
null.

Two distinctions this module refuses to collapse:

  * An empty transcript and a failed job. "She didn't say anything" and "the
    service timed out" look identical in a recipe and are opposite facts.
  * Recognition confidence and stated precision. Transcribe being 58% sure
    it heard "fifteen" says nothing about whether the cook meant fifteen or
    fifty; it is a reason to ask, not a reason to round.
"""
from __future__ import annotations

import json
import time
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import config
from . import lexicon as L
from .models import Evidence

# Below this, a number is worth asking about rather than printing.
SHAKY_CONFIDENCE = 0.75
# Words that mean the thing after them did not go in.
NEGATIONS = [
    "don't", "dont", "do not", "no", "without", "never", "skip", "avoid",
    "mat", "nahi", "नहीं", "मत", "बिना", "वेண்டாம்",
]
# Said to the camera, not about the food.
PLEASANTRIES = [
    "hello", "hi friends", "namaste", "नमस्ते", "welcome", "subscribe",
    "like and share", "thank you", "शुक्रिया", "धन्यवाद", "वणக்கம்",
    "today we are making", "aaj hum banayenge",
]


class TranscribeUnavailable(RuntimeError):
    """The service or the bucket is not reachable for this account."""


def _client(name: str):
    import boto3
    return boto3.client(name, region_name=config.AWS_REGION)


# --- the job ---------------------------------------------------------------

def upload(path: Path, key: str) -> str:
    bucket = config.require("ANDAAZ_BUCKET", config.BUCKET)
    _client("s3").upload_file(str(path), bucket, key)
    return f"s3://{bucket}/{key}"


def start_job(media_uri: str, job_name: str | None = None,
              languages: Optional[list[str]] = None) -> str:
    """One job per file, named so a timeout can find it again.

    Resubmitting after a timeout is how you get billed twice for one minute
    of audio, so the name is the caller's handle on a job that may still be
    running.
    """
    job_name = job_name or f"andaaz-{uuid.uuid4().hex[:10]}"
    languages = languages or config.LANGUAGES
    settings = {
        "TranscriptionJobName": job_name,
        "Media": {"MediaFileUri": media_uri},
        "MediaFormat": "wav",
    }
    if len(languages) > 1:
        settings["IdentifyMultipleLanguages"] = True
        settings["LanguageOptions"] = languages
    elif languages:
        # A known single language is better served by the single-language
        # path, which supports more languages than the multi-language list.
        settings["LanguageCode"] = languages[0]
    else:
        settings["IdentifyLanguage"] = True
    _client("transcribe").start_transcription_job(**settings)
    return job_name


def status(job_name: str) -> dict:
    job = _client("transcribe").get_transcription_job(
        TranscriptionJobName=job_name)
    return job["TranscriptionJob"]


def wait(job_name: str, timeout: float = 240, poll: float = 5) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        info = status(job_name)
        state = info["TranscriptionJobStatus"]
        if state == "COMPLETED":
            return info
        if state == "FAILED":
            raise TranscribeUnavailable(
                f"Transcribe failed: {info.get('FailureReason')}")
        time.sleep(poll)
    raise TimeoutError(
        f"job {job_name} is still running after {timeout}s. It was not "
        f"cancelled: check it with status({job_name!r}) rather than "
        f"submitting the same audio again."
    )


def fetch_transcript(info: dict) -> dict:
    """Read the result from its link, which is only valid for a few minutes."""
    url = info["Transcript"]["TranscriptFileUri"]
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310
        return json.loads(response.read())


def cleanup(job_name: str, key: str | None = None) -> list[str]:
    """Remove what this run created, once it is finished with.

    Only objects and jobs this application made. Nothing else is touched.
    """
    done: list[str] = []
    if job_name:
        try:
            _client("transcribe").delete_transcription_job(
                TranscriptionJobName=job_name)
            done.append(f"job {job_name}")
        except Exception:
            pass
    if key and config.BUCKET:
        try:
            _client("s3").delete_object(Bucket=config.BUCKET, Key=key)
            done.append(f"s3://{config.BUCKET}/{key}")
        except Exception:
            pass
    return done


# --- reading the result ----------------------------------------------------

@dataclass
class Word:
    text: str
    start_ms: Optional[int]
    end_ms: Optional[int]
    confidence: Optional[float]


@dataclass
class Segment:
    """One stretch of speech, with the times the service actually measured."""
    text: str
    start_ms: Optional[int]
    end_ms: Optional[int]
    language: str = "und"
    words: list[Word] = field(default_factory=list)

    @property
    def min_confidence(self) -> Optional[float]:
        scores = [w.confidence for w in self.words
                  if w.confidence is not None and w.text.strip()]
        return min(scores) if scores else None

    @property
    def shaky_numbers(self) -> list[str]:
        """Numerals the recogniser was unsure of. These become questions."""
        out = []
        for word in self.words:
            if word.confidence is None or word.confidence >= SHAKY_CONFIDENCE:
                continue
            if any(c.isdigit() for c in word.text) or \
                    word.text.lower() in L.WORD_NUMBERS:
                out.append(word.text)
        return out


def _ms(value) -> Optional[int]:
    try:
        return int(round(float(value) * 1000))
    except (TypeError, ValueError):
        return None


def _words_from(items: list[dict], offset_ms: int = 0) -> list[Word]:
    """Word times and confidences, with punctuation joined onto its word."""
    out: list[Word] = []
    for item in items:
        best = (item.get("alternatives") or [{}])[0]
        content = best.get("content", "")
        if not content:
            continue
        if item.get("type") == "punctuation":
            if out:
                out[-1].text += content
            continue
        start, end = _ms(item.get("start_time")), _ms(item.get("end_time"))
        try:
            confidence = float(best.get("confidence"))
        except (TypeError, ValueError):
            confidence = None
        out.append(Word(
            text=content,
            start_ms=None if start is None else start + offset_ms,
            end_ms=None if end is None else end + offset_ms,
            confidence=confidence,
        ))
    return out


def to_segments(transcript: dict, offset_ms: int = 0) -> list[Segment]:
    """Flatten Transcribe output into timed lines.

    `audio_segments` gives the grouping and the language of each stretch;
    `items` gives the word times. Where a segment carries neither, its times
    stay null - an unmeasured moment is not improved by making one up.
    """
    results = transcript.get("results", {}) or {}
    items = results.get("items", []) or []
    words_by_index = {n: item for n, item in enumerate(items)}

    segments: list[Segment] = []
    for raw in results.get("audio_segments", []) or []:
        text = (raw.get("transcript") or "").strip()
        if not text:
            continue
        indexes = raw.get("items") or []
        words = _words_from(
            [words_by_index[i] for i in indexes if i in words_by_index],
            offset_ms)
        start, end = _ms(raw.get("start_time")), _ms(raw.get("end_time"))
        segments.append(Segment(
            text=text,
            start_ms=None if start is None else start + offset_ms,
            end_ms=None if end is None else end + offset_ms,
            language=raw.get("language_code") or "und",
            words=words,
        ))
    if segments:
        return segments

    # No segment grouping: build lines from the word times themselves, and
    # end each one where its last word actually ended.
    words = _words_from(items, offset_ms)
    if not words:
        return []
    line: list[Word] = []
    for word in words:
        if line and word.start_ms is not None and line[0].start_ms is not None \
                and word.start_ms - line[0].start_ms > 15_000:
            segments.append(_line(line))
            line = []
        line.append(word)
    if line:
        segments.append(_line(line))
    return segments


def _line(words: list[Word]) -> Segment:
    starts = [w.start_ms for w in words if w.start_ms is not None]
    ends = [w.end_ms for w in words if w.end_ms is not None]
    return Segment(
        text=" ".join(w.text for w in words).strip(),
        # The last word's measured end. Never the first word's start plus a
        # round number, which is what the previous version did.
        start_ms=min(starts) if starts else None,
        end_ms=max(ends) if ends else None,
        words=words,
    )


def language_mix(transcript: dict, segments: list[Segment] | None = None) -> str:
    """How much of the audio was in each language, as the service measured it."""
    results = transcript.get("results", {}) or {}
    reported = results.get("language_codes") or []
    durations: dict[str, float] = {}
    for entry in reported:
        try:
            durations[entry["language_code"]] = float(
                entry.get("duration_in_seconds", 0))
        except (KeyError, TypeError, ValueError):
            continue
    total = sum(durations.values())
    if total > 0:
        return ", ".join(
            f"{code} {round(100 * seconds / total)}%"
            for code, seconds in sorted(durations.items(),
                                        key=lambda kv: -kv[1])
        )
    # Nothing reported: say nothing rather than counting segments and
    # presenting the result as if it were a measurement of the audio.
    return ""


# --- into evidence ---------------------------------------------------------

def _negated(text: str) -> bool:
    """Does this sentence say the thing did NOT go in?

    "Don't add sugar" names an ingredient and a quantity of zero. Treating
    it as an addition is the worst kind of error here, because the resulting
    recipe reads perfectly.
    """
    folded = L.fold_punctuation(text).lower()
    return L.has_any_word(folded, NEGATIONS) is not None


def _pleasantry(text: str) -> bool:
    return L.has_any(text, PLEASANTRIES) is not None


def to_evidence(segments: list[Segment], track_id: str = "audio1",
                prefix: str = "a") -> list[Evidence]:
    """Spoken lines as records the rest of the app cites.

    Lines that are greetings, or that say an ingredient was left out, are
    kept as evidence and tagged so they never become an addition. Deleting
    them would lose the instruction "no sugar", which is a real one.
    """
    from . import captions

    out: list[Evidence] = []
    for n, segment in enumerate(segments, start=1):
        flags: list[str] = []
        role = captions.tag_role(segment.text)
        if _negated(segment.text):
            flags.append("negated")
            role = "note"
        if _pleasantry(segment.text):
            flags.append("not_about_the_food")
            role = "note"
        confidence = segment.min_confidence
        if confidence is not None and confidence < SHAKY_CONFIDENCE:
            flags.append("low_confidence")
        if segment.shaky_numbers:
            flags.append("number_unconfirmed")
        if segment.start_ms is None:
            flags.append("untimed")

        out.append(Evidence(
            id=f"{prefix}{n}",
            source="speech",
            raw=segment.text,
            lineage_id=f"{track_id}:{n}",
            track_id=track_id,
            origin="original",
            start_ms=segment.start_ms,
            end_ms=segment.end_ms,
            anchor_ms=segment.start_ms,
            language=segment.language,
            role=role,
            quality_flags=flags,
            reader="amazon-transcribe",
            # One person saying something once. Repetition across frames is
            # an OCR idea; it has no meaning for speech.
            support=1,
            numeric_support=1 if "number_unconfirmed" not in flags else 0,
        ))
    return out
