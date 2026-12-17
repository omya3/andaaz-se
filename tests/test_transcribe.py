"""Reading Transcribe output, with recorded responses.

Shaped like the real thing - audio_segments for grouping, items for word
times, language_codes for proportions - so the parsing is exercised without
the service, which this account cannot reach anyway.

The case these exist for: the first version of this module ended its last
line at "first word plus fifteen seconds". That put a confident timestamp on
a moment nobody had measured, and a confident wrong timestamp is how a cue
gets matched to the wrong pan.
"""
import pytest

from andaaz import transcribe
from andaaz.models import Evidence


def word(text, start, end, confidence=0.99, kind="pronunciation"):
    item = {"type": kind, "alternatives": [
        {"content": text, "confidence": str(confidence)}]}
    if kind == "pronunciation":
        item["start_time"] = str(start)
        item["end_time"] = str(end)
    return item


RECORDED = {
    "results": {
        "transcripts": [{"transcript": "aadha kilo gajar daalo. thoda sa ghee."}],
        "items": [
            word("aadha", 1.0, 1.4),
            word("kilo", 1.4, 1.8),
            word("gajar", 1.8, 2.3),
            word("daalo", 2.3, 2.7),
            word(".", 0, 0, 0.0, "punctuation"),
            word("thoda", 5.0, 5.3),
            word("sa", 5.3, 5.5),
            word("ghee", 5.5, 5.9),
            word(".", 0, 0, 0.0, "punctuation"),
        ],
        "audio_segments": [
            {"id": 0, "transcript": "aadha kilo gajar daalo.",
             "start_time": "1.0", "end_time": "2.7",
             "items": [0, 1, 2, 3, 4], "language_code": "hi-IN"},
            {"id": 1, "transcript": "thoda sa ghee.",
             "start_time": "5.0", "end_time": "5.9",
             "items": [5, 6, 7, 8], "language_code": "hi-IN"},
        ],
        "language_codes": [
            {"language_code": "hi-IN", "duration_in_seconds": "24.0"},
            {"language_code": "en-IN", "duration_in_seconds": "8.0"},
        ],
    }
}


def test_segments_carry_the_times_the_service_measured():
    segments = transcribe.to_segments(RECORDED)
    assert [(s.start_ms, s.end_ms) for s in segments] == [(1000, 2700),
                                                          (5000, 5900)]
    assert [s.language for s in segments] == ["hi-IN", "hi-IN"]


def test_punctuation_joins_the_word_before_it():
    segments = transcribe.to_segments(RECORDED)
    assert segments[0].words[-1].text == "daalo."
    assert all(w.text.strip() for w in segments[0].words)


def test_no_segment_grouping_still_gives_real_end_times():
    """The bug this file exists for: a fabricated fifteen-second end."""
    without = {"results": {"items": RECORDED["results"]["items"]}}
    segments = transcribe.to_segments(without)
    assert len(segments) == 1
    assert segments[0].start_ms == 1000
    # 5900, the last word's measured end - not 1000 + 15000.
    assert segments[0].end_ms == 5900


def test_an_untimed_transcript_keeps_null_times_rather_than_inventing_them():
    bare = {"results": {"items": [
        {"type": "pronunciation",
         "alternatives": [{"content": "gajar", "confidence": "0.9"}]}]}}
    segments = transcribe.to_segments(bare)
    assert segments[0].start_ms is None and segments[0].end_ms is None
    records = transcribe.to_evidence(segments)
    assert "untimed" in records[0].quality_flags


def test_an_offset_is_added_once():
    segments = transcribe.to_segments(RECORDED, offset_ms=30_000)
    assert segments[0].start_ms == 31_000
    assert segments[0].words[0].start_ms == 31_000


def test_language_proportions_come_from_the_service_not_a_segment_count():
    assert transcribe.language_mix(RECORDED) == "hi-IN 75%, en-IN 25%"


def test_nothing_is_claimed_when_the_service_reported_no_proportions():
    assert transcribe.language_mix({"results": {"items": []}}) == ""


# --- what a line is allowed to become --------------------------------------

def shaky(text, confidence):
    items = []
    for index, piece in enumerate(text.split()):
        items.append(word(piece, index, index + 0.4, confidence))
    return {"results": {"items": items, "audio_segments": [
        {"id": 0, "transcript": text, "start_time": "0",
         "end_time": str(len(text.split())), "language_code": "en-IN",
         "items": list(range(len(items)))}]}}


def test_a_number_the_recogniser_was_unsure_of_is_flagged_not_rounded():
    segments = transcribe.to_segments(shaky("add fifteen grams", 0.42))
    assert segments[0].shaky_numbers == ["fifteen"]
    records = transcribe.to_evidence(segments)
    assert "number_unconfirmed" in records[0].quality_flags
    assert "low_confidence" in records[0].quality_flags


def test_confidence_is_about_recognition_not_about_what_the_cook_meant():
    """A clearly-heard "thoda sa" is still a vague quantity."""
    segments = transcribe.to_segments(shaky("thoda sa ghee", 0.99))
    records = transcribe.to_evidence(segments)
    assert "low_confidence" not in records[0].quality_flags
    from andaaz import timeline
    events = timeline.build_events(records)
    ghee = next(u for e in events for u in e.uses if u.name == "ghee")
    assert ghee.amount.status == "vague"
    assert ghee.amount.value is None


def test_dont_add_sugar_never_becomes_an_addition():
    segments = transcribe.to_segments(shaky("do not add sugar", 0.98))
    records = transcribe.to_evidence(segments)
    assert "negated" in records[0].quality_flags
    assert records[0].role == "note"
    from andaaz import timeline
    events = timeline.build_events(records)
    assert all(u.name != "sugar" for e in events for u in e.uses)
    # ...but the instruction survives as evidence, because it is one.
    assert "sugar" in records[0].raw


def test_a_greeting_is_kept_but_is_not_a_step():
    segments = transcribe.to_segments(
        shaky("hello friends welcome to my kitchen", 0.97))
    records = transcribe.to_evidence(segments)
    assert "not_about_the_food" in records[0].quality_flags
    assert records[0].role == "note"


def test_a_spoken_amount_flows_into_the_same_event_logic_as_a_caption():
    segments = transcribe.to_segments(shaky("aadha kilo gajar", 0.96))
    records = transcribe.to_evidence(segments)
    from andaaz import timeline
    events = timeline.build_events(records)
    carrot = next(u for e in events for u in e.uses if u.name == "carrot")
    assert (carrot.amount.value, carrot.amount.unit) == ("1/2", "kg")
    assert carrot.amount.status == "explicit"
    assert records[0].source == "speech"


def test_an_empty_transcript_produces_nothing_and_raises_nothing():
    assert transcribe.to_segments({"results": {}}) == []
    assert transcribe.to_evidence([]) == []


def test_a_single_known_language_uses_the_single_language_path(monkeypatch):
    sent = {}

    class Stub:
        def start_transcription_job(self, **kwargs):
            sent.update(kwargs)

    monkeypatch.setattr(transcribe, "_client", lambda name: Stub())
    transcribe.start_job("s3://b/k", job_name="j", languages=["mr-IN"])
    assert sent["LanguageCode"] == "mr-IN"
    assert "IdentifyMultipleLanguages" not in sent

    sent.clear()
    transcribe.start_job("s3://b/k", job_name="j", languages=["hi-IN", "en-IN"])
    assert sent["IdentifyMultipleLanguages"] is True
    assert sent["LanguageOptions"] == ["hi-IN", "en-IN"]


def test_cleanup_removes_the_upload_even_when_no_job_was_created(monkeypatch):
    """A job that never started still leaves the audio in the bucket."""
    deleted = []

    class S3:
        def delete_object(self, Bucket, Key):
            deleted.append(Key)

    monkeypatch.setattr(transcribe.config, "BUCKET", "test-bucket")
    monkeypatch.setattr(transcribe, "_client",
                        lambda name: S3() if name == "s3" else None)
    done = transcribe.cleanup("", key="uploads/abc/audio.wav")
    assert deleted == ["uploads/abc/audio.wav"]
    assert done == ["s3://test-bucket/uploads/abc/audio.wav"]


def test_a_timeout_does_not_resubmit_the_same_audio(monkeypatch):
    calls = []

    class Stub:
        def get_transcription_job(self, TranscriptionJobName):
            calls.append(TranscriptionJobName)
            return {"TranscriptionJob": {"TranscriptionJobStatus": "IN_PROGRESS"}}

    monkeypatch.setattr(transcribe, "_client", lambda name: Stub())
    monkeypatch.setattr(transcribe.time, "sleep", lambda _s: None)
    with pytest.raises(TimeoutError) as caught:
        transcribe.wait("andaaz-abc", timeout=0.05, poll=0.01)
    # The message has to tell the caller how to find the job again, because
    # the alternative is paying for the same minute of audio twice.
    assert "andaaz-abc" in str(caught.value)
    assert "status(" in str(caught.value)
