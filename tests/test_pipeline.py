"""Branch independence and the demo-safety rules.

No media and no network: the readers are replaced, and what is under test is
the pipeline's behaviour when one of them misbehaves. A demo that hangs is a
demo that did not happen, and a branch that takes the others down with it is
worse than a branch that was never there.
"""
import time

import pytest

from andaaz import config, pipeline, timeline
from andaaz.models import Evidence, Run


def test_a_failed_listen_does_not_stop_anything_else(monkeypatch, tmp_path):
    """The case this project has actually hit: Transcribe refuses the account."""
    run = Run(run_id="t", duration_ms=10_000)
    evidence: list[Evidence] = []

    def explode(*_args, **_kwargs):
        raise RuntimeError("SubscriptionRequiredException")

    monkeypatch.setattr(pipeline.media, "extract_audio", explode)
    pipeline._listen(run, tmp_path / "v.mp4", tmp_path, evidence,
                     on_progress=lambda _m: None)

    assert run.branches["speech"].state == "failed"
    assert run.branches["speech"].retryable is True
    # Unknown, not absent. We did not find out whether anyone spoke.
    assert run.presence["speech"] == "unknown"
    assert any("not the same as the video having no narration" in w
               for w in run.warnings)


def test_a_transcription_that_times_out_is_left_alone(monkeypatch, tmp_path):
    run = Run(run_id="t", duration_ms=10_000)

    monkeypatch.setattr(pipeline.media, "extract_audio",
                        lambda _v, dest: dest)
    monkeypatch.setattr(pipeline.transcribe, "upload",
                        lambda _p, _k: "s3://b/k")
    monkeypatch.setattr(pipeline.transcribe, "start_job",
                        lambda _uri: "andaaz-held")
    monkeypatch.setattr(pipeline.transcribe, "wait",
                        lambda *_a, **_k: (_ for _ in ()).throw(
                            TimeoutError("job andaaz-held still running")))
    removed = []
    monkeypatch.setattr(pipeline.transcribe, "cleanup",
                        lambda job, key: removed.append((job, key)) or [])

    pipeline._listen(run, tmp_path / "v.mp4", tmp_path, [],
                     on_progress=lambda _m: None)

    assert run.branches["speech"].state == "failed"
    assert any("billed twice" in w for w in run.warnings)


def test_audio_uploaded_before_a_failed_job_is_still_deleted(monkeypatch,
                                                             tmp_path):
    run = Run(run_id="t", duration_ms=10_000)
    removed = []

    monkeypatch.setattr(pipeline.media, "extract_audio", lambda _v, dest: dest)
    monkeypatch.setattr(pipeline.transcribe, "upload", lambda _p, _k: "s3://b/k")
    monkeypatch.setattr(pipeline.transcribe, "start_job",
                        lambda _uri: (_ for _ in ()).throw(
                            RuntimeError("SubscriptionRequiredException")))

    def cleanup(job, key):
        removed.append((job, key))
        return [f"s3://bucket/{key}"]

    monkeypatch.setattr(pipeline.transcribe, "cleanup", cleanup)
    pipeline._listen(run, tmp_path / "v.mp4", tmp_path, [],
                     on_progress=lambda _m: None)

    assert removed and removed[0][1].endswith("audio.wav")
    assert run.coverage["cleaned_up"]


def test_an_empty_transcript_is_not_a_failure(monkeypatch, tmp_path):
    run = Run(run_id="t", duration_ms=10_000)
    monkeypatch.setattr(pipeline.media, "extract_audio", lambda _v, dest: dest)
    monkeypatch.setattr(pipeline.transcribe, "upload", lambda _p, _k: "s3://b/k")
    monkeypatch.setattr(pipeline.transcribe, "start_job", lambda _uri: "j")
    monkeypatch.setattr(pipeline.transcribe, "wait", lambda *_a, **_k: {})
    monkeypatch.setattr(pipeline.transcribe, "fetch_transcript",
                        lambda _i: {"results": {}})
    monkeypatch.setattr(pipeline.transcribe, "cleanup", lambda *_a: [])

    pipeline._listen(run, tmp_path / "v.mp4", tmp_path, [],
                     on_progress=lambda _m: None)

    assert run.branches["speech"].state == "empty"
    # Listened to, and nothing was said. That is knowledge, not a gap.
    assert run.presence["speech"] == "absent"


def test_the_wait_is_bounded_short_enough_for_a_demo():
    assert config.SPEECH_TIMEOUT <= 300
    assert config.RUN_DEADLINE <= 600
