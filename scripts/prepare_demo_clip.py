#!/usr/bin/env python3
"""Get a silent-pour clip ready to show, without calling anything.

    python scripts/prepare_demo_clip.py <clip> [--start 2.0] [--seconds 10]

Everything here is local. It never contacts AWS, and it is the step that
happens *before* anyone is asked to approve a Bedrock call, so that the
approval is given against facts rather than an estimate:

- what is actually in the file (audio, duration, size),
- a silent copy if the original has an audio track, original untouched,
- a trim if the clip is long enough to need more than one request,
- the local baseline, run through the real pipeline with the cloud off,
- the exact frames the vision branch would send, written out to look at.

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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from andaaz import config, media, pipeline, vision  # noqa: E402

# One Converse request covers one window. Longer than this and the planner
# produces a second, which the approval does not cover.
ONE_REQUEST_SECONDS = vision.WINDOW_MS / 1000


def strip_audio(source: Path, dest: Path) -> Path:
    """A silent copy, with the original left exactly as it was."""
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-i", str(source),
         "-an", "-c:v", "copy", str(dest)],
        check=True,
    )
    return dest


def trim(source: Path, dest: Path, start: float, seconds: float) -> Path:
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-ss", str(start),
         "-t", str(seconds), "-i", str(source), "-an",
         "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", str(dest)],
        check=True,
    )
    return dest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip")
    parser.add_argument("--start", type=float, default=0.0,
                        help="seconds into the clip the pour begins")
    parser.add_argument("--seconds", type=float, default=10.0,
                        help="length to keep if the clip must be trimmed")
    parser.add_argument("--workdir",
                        default="/private/tmp/claude-501/s/959958526162/"
                                "scratchpad/demo_clip")
    args = parser.parse_args()

    source = Path(args.clip).expanduser().resolve()
    if not source.exists():
        print(f"no such file: {source}", file=sys.stderr)
        return 2

    work = Path(args.workdir)
    work.mkdir(parents=True, exist_ok=True)
    print(f"source        {source}")

    probe = media.probe(source)
    print(f"              {probe.duration_ms / 1000:.1f}s "
          f"{probe.width}x{probe.height}  audio={probe.has_audio}")

    # --- the file we will actually use ------------------------------------
    clip = source
    notes: list[str] = []
    if probe.has_audio:
        clip = strip_audio(source, work / f"{source.stem}_silent.mp4")
        notes.append("the original had an audio track; a silent copy was made "
                     "and the original left alone")
        probe = media.probe(clip)

    if probe.duration_ms / 1000 > ONE_REQUEST_SECONDS:
        clip = trim(clip, work / f"{source.stem}_cut.mp4",
                    args.start, args.seconds)
        notes.append(f"trimmed to {args.seconds:.0f}s from {args.start:.1f}s, "
                     f"so the vision branch plans one request and not two")
        probe = media.probe(clip)

    print(f"will use      {clip}")
    print(f"              {probe.duration_ms / 1000:.1f}s "
          f"{probe.width}x{probe.height}  audio={probe.has_audio}")
    for note in notes:
        print(f"              - {note}")

    if probe.has_audio:
        print("\nSTOP: this file still has an audio track.", file=sys.stderr)
        return 1

    # --- the local baseline, through the real pipeline --------------------
    print("\n--- local baseline (cloud off) ---")
    run = pipeline.preview(clip, lambda m: print(f"  . {m}"), allow_cloud=False)
    print(f"result        {run.result_kind} - {run.reason}")
    print(f"branches      {{{', '.join(f'{k}: {v.state}' for k, v in run.branches.items())}}}")
    print(f"events        {len(run.events)}   published quantities "
          f"{run.published_quantities}")
    for event in run.events:
        print(f"              {event.id} {event.order_flags} {event.action!r}")
    baseline = work / "local_baseline.json"
    baseline.write_text(json.dumps(run.to_dict(), indent=2, ensure_ascii=False))
    print(f"saved         {baseline}")

    # --- exactly what the vision branch would send ------------------------
    print("\n--- what one Bedrock request would carry ---")
    frames = media.decode_frames(clip, work / "frames",
                                 fps=config.SCAN_FPS,
                                 long_edge=config.SCAN_LONG_EDGE)
    windows = vision.plan_windows(frames, probe.duration_ms or 0, [])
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
    print(f"\nrequests      {len(windows)} (approval covers 1)")
    print(f"images        {len(chosen.frames)}, {total / 1024:.0f} KB in total")
    print(f"written to    {outbox}")
    print(f"model         {config.BEDROCK_VISION_MODEL_ID or '(unset in .env)'}")
    print(f"region        {config.AWS_REGION}")
    print(f"ceilings      MAX_IMAGE_CALLS={vision.MAX_IMAGE_CALLS}  "
          f"MAX_IMAGES_PER_CALL={vision.MAX_IMAGES_PER_CALL}")
    print("\nNo AWS call was made by this script.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
