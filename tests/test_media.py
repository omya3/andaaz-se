"""Tests that touch real files.

Still offline - ffmpeg and Tesseract are local subprocesses - but these need
the sample clips, which are git-ignored, so they skip cleanly on a machine
that does not have them.

The pour pair is the one that matters. Both clips show the same two and a
half seconds of water going into a pot. One has the caption; in the other it
is blacked out. The amount must disappear with the caption, and the app must
not quietly keep claiming water.
"""
from pathlib import Path

import pytest

from andaaz import captions, config, media, pipeline

SAMBAR = config.SAMPLES_DIR / "sambar_clip.mp4"
POUR_A = config.SAMPLES_DIR / "pour_a.mp4"
POUR_B = config.SAMPLES_DIR / "pour_b.mp4"

needs_sambar = pytest.mark.skipif(not SAMBAR.exists(), reason="sample clip absent")
needs_pours = pytest.mark.skipif(not (POUR_A.exists() and POUR_B.exists()),
                                 reason="pour clips absent")
needs_ocr = pytest.mark.skipif(not captions.available(), reason="tesseract absent")


@needs_sambar
def test_probe_reports_what_is_really_in_the_file():
    found = media.probe(SAMBAR)
    assert found.duration_ms == 120_000
    assert (found.width, found.height) == (1280, 720)
    assert found.has_audio is True
    # No subtitle stream: every instruction in this clip is painted on.
    assert found.subtitle_tracks == []
    assert found.is_portrait is False


def test_an_unreadable_file_is_refused_before_anything_else(tmp_path):
    empty = tmp_path / "nothing.mp4"
    empty.write_bytes(b"")
    with pytest.raises(media.MediaUnreadable):
        media.probe(empty)

    garbage = tmp_path / "garbage.mp4"
    garbage.write_bytes(b"not a video, just some bytes" * 40)
    with pytest.raises(media.MediaUnreadable):
        media.probe(garbage)


@needs_sambar
def test_frame_times_come_from_the_sampling_rate_and_say_so(tmp_path):
    frames = media.decode_frames(SAMBAR, tmp_path / "f", fps=2.0,
                                 duration_ms=10_000)
    assert len(frames) >= 19
    assert frames[0].time_ms == 0
    assert frames[4].time_ms == 2000
    # Never presented as the container's own timestamps.
    assert all(f.approximate_time for f in frames)


@needs_pours
@needs_ocr
def test_the_amount_disappears_with_the_caption(tmp_path):
    """The silent pour comparison.

    Run B first, so nothing learned from the labelled clip can colour it.
    """
    blind = pipeline.preview(POUR_B)
    labelled = pipeline.preview(POUR_A)

    def captions_of(run):
        return " ".join(e.raw for e in run.evidence).lower()

    # B: a pour, and no claim about what was poured or how much.
    assert blind.published_quantities == 0
    assert "cup" not in captions_of(blind)
    assert blind.result_kind in ("insufficient", "notes", "partial")

    # A: the same pour, with the label, and now there is a number.
    assert "water" in captions_of(labelled)
    waters = [u for e in labelled.events for u in e.uses if u.name == "water"]
    assert waters, "the labelled clip should recover the water addition"
    assert any(u.amount.value == "1.5" and u.amount.unit == "cup"
               for u in waters)

    # And the number came from the text, not from the picture.
    source_ids = [i for u in waters for i in u.amount.evidence_ids]
    assert all(labelled.by_id(i).source == "overlay" for i in source_ids)


@needs_pours
def test_a_clip_with_no_sound_never_reaches_for_the_cloud():
    run = pipeline.preview(POUR_B)
    assert run.branches["speech"].state == "skipped"
    assert "no audio track" in run.branches["speech"].reason
    assert run.presence["speech"] == "absent"


@needs_sambar
def test_a_local_preview_touches_no_cloud_branch():
    run = pipeline.preview(SAMBAR)
    for name in ("speech", "vision"):
        assert run.branches[name].state in ("skipped", "unavailable")
        assert run.branches[name].retryable is True
    assert run.usage.get("bedrock_calls", 0) == 0
    assert run.usage.get("transcribe_jobs", 0) == 0


@needs_sambar
@needs_ocr
def test_the_sambar_clip_produces_two_separate_water_additions():
    run = pipeline.preview(SAMBAR)
    waters = [(e.stage, u.amount.value, u.amount.unit)
              for e in run.events for u in e.uses if u.name == "water"]
    assert len(waters) == 2
    assert {w[1] for w in waters} == {"1.5", "2.5"}
    assert waters[0][0] != waters[1][0]


@needs_sambar
@needs_ocr
def test_the_turmeric_caption_becomes_a_question_not_an_amount():
    run = pipeline.preview(SAMBAR)
    turmeric = [u for e in run.events for u in e.uses
                if u.name == "turmeric" and (e.start_ms or 0) < 30_000]
    assert turmeric, "the first turmeric addition should still be a step"
    assert turmeric[0].amount.status == "review"
    assert turmeric[0].amount.value is None
    assert any("turmeric" in q.prompt for q in run.questions)


@needs_sambar
@needs_ocr
def test_every_photo_counted_is_a_photo_that_opens():
    from PIL import Image
    run = pipeline.preview(SAMBAR)
    assert run.photo_count > 0
    for path in run.photos.values():
        assert Path(path).exists()
        with Image.open(path) as image:
            image.verify()


@needs_sambar
def test_an_oversized_file_is_refused_with_a_way_out(monkeypatch):
    monkeypatch.setattr(config, "MAX_INPUT_MB", 1)
    with pytest.raises(pipeline.InputRejected) as caught:
        pipeline.preview(SAMBAR)
    assert "make_clip.py" in str(caught.value)


@needs_sambar
@needs_ocr
def test_every_question_can_show_the_pixels_it_is_about(tmp_path):
    """A question about a reading is unanswerable without its own crop."""
    from PIL import Image
    run = pipeline.preview(SAMBAR)
    assert run.questions, "expected at least one open question"
    for question in run.questions:
        saved = [run.crops[i] for i in question.source_ids if i in run.crops]
        assert saved, f"{question.id} has no picture of its source"
        with Image.open(saved[0]) as crop:
            crop.verify()


@needs_pours
@needs_ocr
def test_the_blind_pour_reports_an_action_and_names_nothing():
    run = pipeline.preview(POUR_B)
    assert run.published_quantities == 0
    named = [u.name for e in run.events for u in e.uses]
    assert "water" not in named
    assert all(u.identity_status == "unknown"
               for e in run.events for u in e.uses)
