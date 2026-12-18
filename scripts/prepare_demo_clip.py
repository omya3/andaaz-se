#!/usr/bin/env python3
"""Get the controlled pour pair ready to show, without calling anything.

    python scripts/prepare_demo_clip.py samples/pour_label.mp4 samples/pour_covered.mp4
    python scripts/prepare_demo_clip.py samples/pour_covered.mp4          # covered only

Two versions of one take: the card readable, and the same frames with only
the card covered. The whole demo rests on them differing in exactly one way,
so this runs both through the real pipeline with the cloud off and prints the
results side by side. The labelled one should publish `1.5 cup water`. The
covered one should publish nothing at all.

Everything here is local. It never contacts AWS, and it is the step that
happens *before* anyone is asked to approve a Bedrock call, so that the
approval is given against facts rather than an estimate:

- what is actually in each file (audio, duration, size),
- a silent copy if either has an audio track, originals untouched,
- a trim if a clip is long enough to need more than one request,
- the local baseline for both, through the production path,
- the exact frames the covered version would send, written out to look at.

One request is the limit the approval is written against. A window is
twelve seconds, so a clip longer than that plans two or more requests and
gets trimmed here rather than quietly costing double.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from andaaz import config, media, pipeline, vision  # noqa: E402
from andaaz.models import Run  # noqa: E402

# One Converse request covers one window. Longer than this and the planner
# produces a second, which the approval does not cover.
ONE_REQUEST_SECONDS = vision.WINDOW_MS / 1000

# Wherever this machine puts temporary files.
DEFAULT_WORKDIR = str(Path(tempfile.gettempdir()) / "andaaz-demo-clip")

# What the card in the controlled take says, and therefore what the labelled
# version has to recover and the covered version has to lose.
EXPECTED = ("water", "1.5", "cup")


@dataclass
class Prepared:
    label: str
    source: Path
    clip: Path
    duration_s: float
    notes: list[str]
    run: Optional[Run] = None


def strip_audio(source: Path, dest: Path) -> Path:
    """A silent copy, with the original left exactly as it was."""
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(source),
                    "-an", "-c:v", "copy", str(dest)], check=True)
    return dest


def trim(source: Path, dest: Path, start: float, seconds: float) -> Path:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(start),
                    "-t", str(seconds), "-i", str(source), "-an",
                    "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
                    str(dest)], check=True)
    return dest


def prepare(label: str, source: Path, work: Path,
            start: float, seconds: float) -> Prepared:
    """Make the file usable, reporting anything that had to change."""
    probe = media.probe(source)
    clip, notes = source, []

    if probe.has_audio:
        clip = strip_audio(source, work / f"{source.stem}_silent.mp4")
        notes.append("had an audio track; silent copy made, original untouched")
        probe = media.probe(clip)

    if probe.duration_ms / 1000 > ONE_REQUEST_SECONDS:
        clip = trim(clip, work / f"{source.stem}_cut.mp4", start, seconds)
        notes.append(f"trimmed to {seconds:.0f}s from {start:.1f}s, so the "
                     f"vision branch plans one request and not two")
        probe = media.probe(clip)

    return Prepared(label, source, clip, probe.duration_ms / 1000, notes)


def describe(run: Run) -> list[str]:
    """What this run would put in front of a cook."""
    lines = [f"result      {run.result_kind} - {run.reason}",
             f"events      {len(run.events)}",
             f"published   {run.published_quantities} quantities"]
    for event in run.events:
        flags = " ".join(event.order_flags)
        lines.append(f"            {event.id} [{flags}] {event.action!r}")
        for use in event.uses:
            lines.append(f"              use {use.name!r} "
                         f"identity={use.identity_status} "
                         f"amount={use.amount.value} ({use.amount.status})")
    for question in run.questions:
        lines.append(f"            Q {question.prompt!r}")
    return lines


def published(run: Run) -> list[tuple[str, Optional[str], Optional[str]]]:
    """Every (ingredient, value, unit) this run actually puts on screen."""
    return [(use.name, use.amount.value, use.amount.unit)
            for event in run.events for use in event.uses
            if use.amount.is_published]


def named(run: Run) -> list[str]:
    """Ingredients this run claims to have identified."""
    return [use.name for event in run.events for use in event.uses
            if use.identity_status == "stated"]


def compare(labelled: Run, covered: Run, expect: tuple) -> bool:
    """Does the pair actually show what the demo says it shows?

    Counting published quantities was not enough. "The labelled one
    published something and the covered one did not" passes even if the
    labelled version read the wrong ingredient, or the wrong number, or
    the right number in the wrong unit - and the covered version can still
    have guessed what the liquid was while publishing no amount, which is
    the failure this project exists to prevent.
    """
    name, value, unit = expect
    print("\n=== the comparison the demo rests on ===")
    print(f"  expecting   {name} {value} {unit} from the card")

    got = published(labelled)
    print(f"  labelled    publishes {got or 'nothing'}")
    has_it = (name, value, unit) in got
    print(f"    {'PASS' if has_it else 'FAIL'} - the card's amount is "
          f"{'recovered' if has_it else 'NOT recovered'}")

    lost = published(covered)
    print(f"  covered     publishes {lost or 'nothing'}")
    none_published = not lost
    print(f"    {'PASS' if none_published else 'FAIL'} - "
          f"{'no amount survives' if none_published else 'an amount SURVIVED'}")

    guessed = [n for n in named(covered) if n != "not identified"]
    clean = not guessed
    print(f"  covered     identifies {guessed or 'nothing'}")
    print(f"    {'PASS' if clean else 'FAIL'} - "
          f"{'the liquid stays unidentified' if clean else 'the identity was INFERRED'}")

    ok = has_it and none_published and clean
    print(f"\n  {'PASS' if ok else 'FAIL'} - the demo "
          f"{'holds' if ok else 'DOES NOT hold'} on this pair")
    if not ok:
        print("  the comparison failed; do not record this pair",
              file=sys.stderr)
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+",
                        help="labelled then covered, or just the covered one")
    parser.add_argument("--start", type=float, default=0.0)
    parser.add_argument("--seconds", type=float, default=10.0)
    parser.add_argument("--expect", nargs=3, default=list(EXPECTED),
                        metavar=("NAME", "VALUE", "UNIT"),
                        help="what the card says; default: water 1.5 cup")
    parser.add_argument("--workdir", default=DEFAULT_WORKDIR,
                        help=f"where the exports and frames go "
                             f"(default: {DEFAULT_WORKDIR})")
    args = parser.parse_args()

    if len(args.clips) > 2:
        print("at most two clips: labelled, then covered", file=sys.stderr)
        return 2
    paths = [Path(c).expanduser().resolve() for c in args.clips]
    for path in paths:
        if not path.exists():
            print(f"no such file: {path}", file=sys.stderr)
            return 2

    work = Path(args.workdir)
    work.mkdir(parents=True, exist_ok=True)
    labels = ["labelled", "covered"] if len(paths) == 2 else ["covered"]

    prepared: list[Prepared] = []
    for label, path in zip(labels, paths):
        print(f"\n=== {label} ===")
        item = prepare(label, path, work, args.start, args.seconds)
        print(f"source      {item.source}")
        print(f"will use    {item.clip}")
        print(f"            {item.duration_s:.1f}s")
        for note in item.notes:
            print(f"            - {note}")
        if media.probe(item.clip).has_audio:
            print("STOP: still has an audio track.", file=sys.stderr)
            return 1
        print(f"--- local baseline, cloud off ---")
        item.run = pipeline.preview(item.clip, lambda m: None,
                                    allow_cloud=False)
        for line in describe(item.run):
            print(f"  {line}")
        out = work / f"local_{label}.json"
        out.write_text(json.dumps(item.run.to_dict(), indent=2,
                                  ensure_ascii=False))
        print(f"  saved       {out}")
        prepared.append(item)

    # --- does the pair behave as the demo claims? -------------------------
    ok = True
    if len(prepared) == 2:
        labelled, covered = prepared
        ok = compare(labelled.run, covered.run, args.expect)

    # --- exactly what the vision branch would send ------------------------
    covered = prepared[-1]
    print("\n=== what one Bedrock request would carry (covered version) ===")
    frames = media.decode_frames(covered.clip, work / "frames",
                                 fps=config.SCAN_FPS,
                                 long_edge=config.SCAN_LONG_EDGE)
    # Through the same function the pipeline calls, with the same evidence,
    # so these are the frames that would actually be sent - including the
    # extra ones the planner adds where local OCR was unsure of a number.
    windows = vision.plan_for_run(frames, int(covered.duration_s * 1000),
                                  covered.run.evidence)
    extra = [e.anchor_ms for e in covered.run.evidence
             if e.source == "overlay" and e.anchor_ms is not None
             and {"number_unconfirmed", "low_confidence"} & set(e.quality_flags)]
    if extra:
        print(f"  (planner also asked for {len(extra)} moment(s) where local "
              f"OCR was unsure: {[t / 1000 for t in extra]})")
    if len(windows) > 1:
        print(f"WARNING: the planner wants {len(windows)} requests. "
              f"Trim further with --seconds.", file=sys.stderr)

    chosen = windows[0]
    outbox = work / "would_send"
    if outbox.exists():
        shutil.rmtree(outbox)
    outbox.mkdir(parents=True)
    total = 0
    for frame in chosen.frames:
        dest = outbox / f"{frame.id}_{frame.time_ms}ms.jpg"
        shutil.copy(frame.path, dest)
        size = dest.stat().st_size
        total += size
        print(f"  {frame.id}  t={frame.time_ms / 1000:5.2f}s  {size / 1024:5.0f} KB")
    print(f"\n  clip        {covered.clip.name}")
    print(f"  requests    {len(windows)} (approval covers 1)")
    print(f"  images      {len(chosen.frames)}, {total / 1024:.0f} KB in total")
    print(f"  written to  {outbox}")
    print(f"  model       {config.BEDROCK_VISION_MODEL_ID or '(unset in .env)'}")
    print(f"  region      {config.AWS_REGION}")
    print(f"  ceilings    MAX_IMAGE_CALLS={vision.MAX_IMAGE_CALLS}  "
          f"MAX_IMAGES_PER_CALL={vision.MAX_IMAGES_PER_CALL}")
    print("\nNo AWS call was made by this script.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
