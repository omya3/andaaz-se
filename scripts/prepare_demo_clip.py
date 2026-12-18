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
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from andaaz import config, media, pipeline, vision  # noqa: E402
from andaaz.models import Run  # noqa: E402

# One Converse request covers one window. Longer than this and the planner
# produces a second, which the approval does not cover.
ONE_REQUEST_SECONDS = vision.WINDOW_MS / 1000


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+",
                        help="labelled then covered, or just the covered one")
    parser.add_argument("--start", type=float, default=0.0)
    parser.add_argument("--seconds", type=float, default=10.0)
    parser.add_argument("--workdir",
                        default="/private/tmp/claude-501/s/959958526162/"
                                "scratchpad/demo_clip")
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
    if len(prepared) == 2:
        print("\n=== the comparison the demo rests on ===")
        labelled, covered = prepared
        got = labelled.run.published_quantities
        lost = covered.run.published_quantities
        print(f"  labelled publishes {got} quantities")
        print(f"  covered  publishes {lost} quantities")
        if got >= 1 and lost == 0:
            print("  PASS - the number disappears with the card")
        else:
            print("  CHECK - expected the labelled clip to publish at least "
                  "one quantity and the covered clip none", file=sys.stderr)

    # --- exactly what the vision branch would send ------------------------
    covered = prepared[-1]
    print("\n=== what one Bedrock request would carry (covered version) ===")
    frames = media.decode_frames(covered.clip, work / "frames",
                                 fps=config.SCAN_FPS,
                                 long_edge=config.SCAN_LONG_EDGE)
    windows = vision.plan_windows(frames, int(covered.duration_s * 1000), [])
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
