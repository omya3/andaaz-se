"""End to end. A video goes in; what we can honestly say about it comes out.

The shape of this file is the whole argument of the project. Each reader is
a branch that runs, fails, or is skipped on its own. None of them can stop
the others, and none of them is allowed to report silence when what actually
happened was an error.

The local preview is the default and needs no account, no key and no network.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Callable, Optional

from . import captions, config, media, transcribe
from . import timeline, validate, vision
from .models import BranchStatus, Evidence, Run

Progress = Callable[[str], None]


def _noop(message: str) -> None:
    pass


class InputRejected(RuntimeError):
    """The file is outside what this build will take on. Raised before any work."""


def _workdir(run_id: str) -> Path:
    """A private directory per run, named unpredictably.

    Two people using one machine should not be able to read each other's
    frames, and a run id that can be guessed is a run that can be read.
    """
    path = config.OUT_DIR / run_id
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def check_input(video: Path) -> None:
    size_mb = video.stat().st_size / (1024 * 1024)
    if size_mb > config.MAX_INPUT_MB:
        raise InputRejected(
            f"That file is {size_mb:.0f} MB and this build takes up to "
            f"{config.MAX_INPUT_MB} MB. Cut a shorter piece first:\n"
            f"  python scripts/make_clip.py '{video}' out.mp4 --duration 120"
        )


def preview(video: Path, on_progress: Progress = _noop,
            allow_cloud: bool = False) -> Run:
    """Everything that can be learned from the file itself.

    No credentials, no upload, no model. On a machine with ffmpeg and
    Tesseract this is the whole app, and on the sambar clip it is most of the
    recipe - because the instructions were drawn onto the picture and the
    soundtrack is music.
    """
    video = Path(video)
    check_input(video)

    started = time.monotonic()

    def out_of_time() -> bool:
        return time.monotonic() - started > config.RUN_DEADLINE

    run_id = uuid.uuid4().hex[:12]
    workdir = _workdir(run_id)
    run = Run(run_id=run_id, source_video=str(video), workdir=str(workdir))
    caps = config.capabilities()

    # --- A. what is in the file -------------------------------------------
    on_progress("Looking at the file")
    try:
        probe = media.probe(video)
    except media.MediaUnreadable as exc:
        run.result_kind = "error"
        run.reason = "access_insufficient"
        run.branches["media"] = BranchStatus("failed", str(exc), retryable=False)
        run.presence = {"speech": "unknown", "overlay": "unknown", "visual": "unknown"}
        _save(run, workdir)
        return run

    run.duration_ms = probe.duration_ms
    run.branches["media"] = BranchStatus("ok", detail_of(probe))
    minutes = (probe.duration_ms or 0) / 60000
    if minutes > config.MAX_MINUTES:
        raise InputRejected(
            f"That clip is {minutes:.1f} minutes and this build takes up to "
            f"{config.MAX_MINUTES:.0f}. Pick a range with scripts/make_clip.py."
        )
    run.warnings.extend(probe.warnings)

    evidence: list[Evidence] = []
    competing: dict[str, list[str]] = {}

    # --- B1. embedded subtitles -------------------------------------------
    text_tracks = [t for t in probe.subtitle_tracks if not t.is_image_based]
    image_tracks = [t for t in probe.subtitle_tracks if t.is_image_based]
    if image_tracks:
        run.warnings.append(
            f"{len(image_tracks)} subtitle track(s) are pictures, not text, "
            "and were not read"
        )
    if not probe.subtitle_tracks:
        run.branches["subtitle"] = BranchStatus(
            "skipped", "this file has no subtitle track")
    elif not text_tracks:
        run.branches["subtitle"] = BranchStatus(
            "unavailable", "the only subtitle tracks are image based",
            retryable=False)
    else:
        track = text_tracks[0]
        on_progress(f"Reading subtitle track {track.index} ({track.language})")
        try:
            srt = media.extract_subtitle_track(video, track.index, workdir / "subs.srt")
            found = captions.parse_srt(srt.read_text(errors="replace"),
                                       track_id=f"sub{track.index}",
                                       language=track.language, prefix="s")
            evidence.extend(found)
            run.branches["subtitle"] = BranchStatus(
                "ok" if found else "empty",
                f"{len(found)} subtitle lines" if found
                else "the track decoded but had no text")
        except Exception as exc:
            run.branches["subtitle"] = BranchStatus(
                "failed", str(exc)[:160], retryable=True)

    # --- B2. text burned into the picture ---------------------------------
    # One decode, shared by every reader that needs pictures. Decoding twice
    # would also mean two sets of frame ids for the same moments, and an id
    # that means two things is worse than no id.
    frames: list[media.Frame] = []
    if caps["ffmpeg"]:
        on_progress("Decoding frames")
        frames = media.decode_frames(video, workdir / "frames",
                                     fps=config.SCAN_FPS,
                                     long_edge=config.SCAN_LONG_EDGE)
        run.coverage["frames_decoded"] = len(frames)
        run.coverage["frame_interval_ms"] = int(1000 / config.SCAN_FPS)
        run.coverage["frame_times"] = "approximate: fixed sampling interval"

    if not caps["ocr"]:
        run.branches["overlay"] = BranchStatus(
            "unavailable", caps["ocr"].reason, retryable=False)
        run.presence["overlay"] = "unknown"
    else:
        if caps["ocr"].reason:
            run.warnings.append(caps["ocr"].reason)
        try:
            language = captions.language_arg(config.OCR_LANGUAGES)
            readings = captions.read_frames(frames, lang=language,
                                            on_progress=on_progress)
            cards = captions.coalesce(captions.merge(readings))
            kept, dropped = captions.select(cards)
            run.coverage["cards_read"] = len(cards)
            run.coverage["cards_kept"] = len(kept)
            run.coverage["cards_discarded_as_noise"] = dropped
            found = captions.to_evidence(kept, lang=language.split("+")[0])
            for record, card in zip(found, kept):
                if card.competing:
                    competing[record.id] = card.competing
            evidence.extend(found)
            run.branches["overlay"] = BranchStatus(
                "ok" if found else "empty",
                f"{len(found)} caption cards read" if found
                else "frames were read and carried no legible text")
            run.presence["overlay"] = "present" if found else "absent"
            run.usage["ocr_calls"] = len(readings)
        except captions.TesseractMissing as exc:
            run.branches["overlay"] = BranchStatus("unavailable", str(exc))
            run.presence["overlay"] = "unknown"
        except Exception as exc:
            run.branches["overlay"] = BranchStatus("failed", str(exc)[:160],
                                                   retryable=True)
            run.presence["overlay"] = "unknown"

    # --- C. speech ---------------------------------------------------------
    if not probe.has_audio:
        run.branches["speech"] = BranchStatus(
            "skipped", "this file has no audio track")
        run.presence["speech"] = "absent"
    elif not allow_cloud:
        run.branches["speech"] = BranchStatus(
            "skipped", "local preview: nothing was uploaded", retryable=True)
        run.presence["speech"] = "unknown"
    elif out_of_time():
        run.branches["speech"] = BranchStatus(
            "skipped", "this run ran out of time before listening",
            retryable=True)
        run.presence["speech"] = "unknown"
    elif not caps["speech"]:
        run.branches["speech"] = BranchStatus(
            "unavailable", caps["speech"].reason, retryable=True)
        run.presence["speech"] = "unknown"
    else:
        _listen(run, video, workdir, evidence, on_progress)

    # --- D. looking at the food -------------------------------------------
    if not allow_cloud:
        run.branches["vision"] = BranchStatus(
            "skipped", "local preview: no images were sent", retryable=True)
        run.presence["visual"] = "unknown"
    elif not caps["vision"]:
        run.branches["vision"] = BranchStatus(
            "unavailable", caps["vision"].reason, retryable=True)
        run.presence["visual"] = "unknown"
    elif not frames:
        run.branches["vision"] = BranchStatus(
            "skipped", "no frames were decoded to look at", retryable=True)
        run.presence["visual"] = "unknown"
    elif out_of_time():
        run.branches["vision"] = BranchStatus(
            "skipped", "this run ran out of time before looking",
            retryable=True)
        run.presence["visual"] = "unknown"
    else:
        # Look where the other readers struggled, as well as on the clock.
        uncertain = [e.anchor_ms for e in evidence
                     if e.source == "overlay" and e.anchor_ms is not None
                     and {"number_unconfirmed", "low_confidence"}
                     & set(e.quality_flags)]
        windows = vision.plan_windows(frames, run.duration_ms or 0,
                                      extra_times_ms=uncertain)
        budget = vision.Budget()
        try:
            seen, notes = vision.look(windows, budget, on_progress=on_progress)
            found = vision.to_evidence(seen, frames)
            found = _fold_rereads(found, evidence, competing)
            evidence.extend(found)
            run.warnings.extend(notes)
            run.usage.update(budget.as_dict())
            run.coverage["windows_looked_at"] = budget.calls_made
            run.coverage["windows_planned"] = len(windows)
            if not windows[0].dense if windows else False:
                run.warnings.append(
                    "a long clip was sampled thinly; detail between the "
                    "sampled moments was not examined")
            run.branches["vision"] = BranchStatus(
                "ok" if found else "empty",
                f"{len(found)} observations from {budget.calls_made} calls"
                if found else "the model looked and reported nothing usable")
            run.presence["visual"] = "present" if found else "absent"
        except Exception as exc:
            run.branches["vision"] = BranchStatus(
                "failed", f"{type(exc).__name__}: {str(exc)[:140]}",
                retryable=True)
            run.presence["visual"] = "unknown"

    # --- E. assemble -------------------------------------------------------
    on_progress("Matching the steps")
    run.evidence = sorted(evidence, key=lambda e: (e.time_ms or 0, e.id))
    run.events = timeline.build_events(run.evidence, competing)
    timeline.attach_views(run.events, run.evidence)
    run.questions = timeline.questions_for(run.events, run.evidence)

    _collect_photos(run, video, workdir, on_progress)

    # Last gate. Anything published that its own sources do not contain is
    # taken back here, whichever branch produced it.
    problems = validate.check(run, apply_fixes=True)
    run.coverage["validation"] = validate.summary(problems)
    for problem in problems:
        if problem.severity == "degrade":
            run.warnings.append(f"withdrawn - {problem.where}: {problem.what}")
    run.questions = timeline.carry_answers(
        run.questions, timeline.questions_for(run.events, run.evidence))
    _collect_crops(run, frames, workdir)

    run.result_kind, run.reason = timeline.classify_result(
        run.events, run.evidence, run.duration_ms, run.branches)
    run.coverage["events"] = len(run.events)
    run.coverage["published_quantities"] = run.published_quantities
    run.coverage["open_questions"] = len(run.questions)
    if run.branches.get("speech") and run.branches["speech"].state == "skipped":
        run.warnings.append(
            "Nothing was listened to. If someone is talking in this clip, "
            "their words are not in this result."
        )

    _save(run, workdir)
    on_progress(f"Done. Everything is in {workdir}")
    return run


def _listen(run: Run, video: Path, workdir: Path,
            evidence: list[Evidence], on_progress: Progress) -> None:
    """The speech branch: extract, upload, transcribe, clean up.

    Every failure mode here is reported as itself. A denied bucket, a job
    that timed out and a recording with nothing but music are three
    different answers, and only one of them means the cook said nothing.
    """
    key = f"uploads/{run.run_id}/audio.wav"
    job = None
    uploaded = False
    try:
        on_progress("Pulling the audio out")
        audio = media.extract_audio(video, workdir / "audio.wav")

        on_progress("Uploading the audio")
        uri = transcribe.upload(audio, key)
        uploaded = True

        on_progress("Transcribing - usually the slowest part")
        job = transcribe.start_job(uri)
        info = transcribe.wait(job, timeout=config.SPEECH_TIMEOUT)
        raw = transcribe.fetch_transcript(info)
        (workdir / "transcript.json").write_text(
            json.dumps(raw, indent=2, ensure_ascii=False))

        segments = transcribe.to_segments(raw)
        found = transcribe.to_evidence(segments)
        evidence.extend(found)
        run.usage["transcribe_jobs"] = 1
        run.usage["audio_seconds"] = round((run.duration_ms or 0) / 1000, 1)
        run.coverage["language_mix"] = transcribe.language_mix(raw, segments)

        if found:
            run.branches["speech"] = BranchStatus(
                "ok", f"{len(found)} spoken lines")
            run.presence["speech"] = "present"
        else:
            # Listened to, and there was nothing to hear. Not a failure.
            run.branches["speech"] = BranchStatus(
                "empty", "the audio was transcribed and carried no speech")
            run.presence["speech"] = "absent"

    except TimeoutError as waited:
        run.branches["speech"] = BranchStatus(
            "failed", f"{waited}", retryable=True)
        run.presence["speech"] = "unknown"
        run.warnings.append(
            "A transcription job may still be running. It was left alone "
            "rather than resubmitted, so it will not be billed twice."
        )
        return
    except Exception as broke:
        reason = f"{type(broke).__name__}: {str(broke)[:160]}"
        run.branches["speech"] = BranchStatus("failed", reason, retryable=True)
        run.presence["speech"] = "unknown"
        run.warnings.append(
            "Listening did not work, so nothing here reflects what was said. "
            "That is not the same as the video having no narration."
        )
    finally:
        # Clean up whatever got as far as existing. A job that never started
        # still leaves the audio sitting in the bucket, and audio of someone
        # cooking in their kitchen is not something to leave lying around
        # because an unrelated call failed.
        if uploaded or job:
            removed = transcribe.cleanup(job or "", key if uploaded else None)
            if removed:
                run.coverage["cleaned_up"] = removed
            elif uploaded:
                run.warnings.append(
                    "The audio was uploaded and could not be deleted again. "
                    f"Remove s3://{config.BUCKET}/{key} yourself."
                )


def _collect_crops(run: Run, frames: list[media.Frame], workdir: Path) -> None:
    """Save a picture of each thing we are about to ask about.

    A question like "is that a quarter teaspoon?" is unanswerable without the
    pixels it came from. Showing a frame from somewhere nearby is worse than
    showing nothing: it looks like evidence and is not.
    """
    from PIL import Image

    by_id = {frame.id: frame for frame in frames}
    folder = workdir / "crops"
    wanted = {source_id for question in run.questions
              for source_id in question.source_ids}
    for source_id in sorted(wanted):
        record = run.by_id(source_id)
        if record is None or not record.frame_ids:
            continue
        frame = next((by_id[i] for i in record.frame_ids if i in by_id), None)
        if frame is None:
            continue
        try:
            with Image.open(frame.path) as picture:
                box = record.bbox
                if box:
                    pad = 14
                    box = (max(0, box[0] - pad), max(0, box[1] - pad),
                           min(picture.width, box[2] + pad),
                           min(picture.height, box[3] + pad))
                    picture = picture.crop(box)
                folder.mkdir(parents=True, exist_ok=True)
                dest = folder / f"crop_{source_id}.jpg"
                picture.convert("RGB").save(dest, quality=92)
            with Image.open(dest) as check:
                check.verify()
            run.crops[source_id] = str(dest)
        except Exception as exc:
            run.warnings.append(
                f"could not save the source picture for {source_id}: "
                f"{str(exc)[:70]}")


def _collect_photos(run: Run, video: Path, workdir: Path,
                    on_progress: Progress) -> None:
    """Pull a real frame for every moment that asked the cook to look.

    A photo is counted only once it has been written and reopened. A step
    with a broken image is a step with no image, which is a fine thing to be.
    """
    from PIL import Image
    folder = workdir / "checkpoints"
    for event in run.events:
        if "needs_view" not in event.order_flags:
            continue
        middle = timeline.best_view_time(event, run.evidence)
        if middle is None:
            middle = int(((event.start_ms or 0)
                          + (event.end_ms or event.start_ms or 0)) / 2)
        frame_id = f"cp_{event.id}"
        dest = folder / f"{frame_id}.jpg"
        try:
            media.extract_frame_ms(video, middle, dest)
            with Image.open(dest) as check:
                check.verify()
            run.photos[frame_id] = str(dest)
            event.checkpoint_frame_id = frame_id
        except Exception as exc:
            run.warnings.append(
                f"no usable frame for {event.action!r} at "
                f"{middle / 1000:.1f}s: {str(exc)[:80]}"
            )
    if run.photos:
        on_progress(f"Pulled {len(run.photos)} frames to look at")


def detail_of(probe: media.Probe) -> str:
    width, height = probe.display_size
    bits = [f"{width}x{height}", f"{(probe.duration_ms or 0) / 1000:.1f}s"]
    bits.append("audio" if probe.has_audio else "no audio")
    bits.append(f"{len(probe.subtitle_tracks)} subtitle track(s)")
    return ", ".join(bits)


def _save(run: Run, workdir: Path) -> None:
    """Write the run out, with no absolute paths or account details in it."""
    payload = asdict(run)
    payload["source_video"] = Path(run.source_video).name
    payload["workdir"] = ""
    payload["photos"] = {k: Path(v).name for k, v in run.photos.items()}
    payload["crops"] = {k: Path(v).name for k, v in run.crops.items()}
    (workdir / "run.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False)
    )


def run(video: Path, on_progress: Progress = _noop) -> Run:
    """The full pass, with whatever cloud branches are actually configured."""
    return preview(video, on_progress=on_progress, allow_cloud=True)


def _fold_rereads(found: list[Evidence], already: list[Evidence],
                  competing: dict[str, list[str]]) -> list[Evidence]:
    """A model reading a caption we already read is not a second witness.

    It is the same printed words read again, so it cannot corroborate them -
    that would let one caption vouch for itself, which is the exact test a
    disputed number has to pass.

    It is not worthless either. Where our own reader was unsure, a second
    reading of the same pixels is a candidate worth putting to the cook. So
    the duplicate is folded into that caption's competing readings and ends
    up among the choices in the question, rather than being published or
    thrown away.
    """
    from difflib import SequenceMatcher

    from . import lexicon as L

    kept: list[Evidence] = []
    for record in found:
        if record.source != "overlay":
            kept.append(record)
            continue
        duplicate = False
        for seen in already:
            if seen.source != "overlay":
                continue
            overlap = (record.start_ms or 0) <= (seen.end_ms or 0) and \
                (seen.start_ms or 0) <= (record.end_ms or 0)
            if not overlap:
                continue
            similarity = SequenceMatcher(
                None, L.fold_punctuation(record.raw).lower(),
                L.fold_punctuation(seen.raw).lower()).ratio()
            if similarity >= 0.6:
                if "also_read_by_model" not in seen.quality_flags:
                    seen.quality_flags.append("also_read_by_model")
                if record.raw.strip() and record.raw != seen.raw:
                    options = competing.setdefault(seen.id, [])
                    if record.raw not in options:
                        options.append(record.raw)
                duplicate = True
                break
        if not duplicate:
            kept.append(record)
    return kept
