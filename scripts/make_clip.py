#!/usr/bin/env python3
"""Cut a short test clip so you are not re-uploading a whole video each run.

    python scripts/make_clip.py big.mp4                      # first 2 min
    python scripts/make_clip.py big.mp4 --start 90 --dur 120 # from 1:30
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from andaaz import media  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--dur", type=float, default=120.0)
    ap.add_argument("--out", default=None)
    ap.add_argument("--full-res", action="store_true")
    args = ap.parse_args()

    src = Path(args.video)
    if not src.exists():
        sys.exit(f"No such file: {src}")

    dest = Path(args.out) if args.out else Path("samples") / f"{src.stem[:40]}_clip.mp4"
    before = src.stat().st_size / 1e6
    print(f"\n  source: {src.name}  ({before:.0f} MB)")
    print(f"  cutting {args.dur:.0f}s from {args.start:.0f}s"
          + ("" if args.full_res else ", scaling to 720p"))

    out = media.make_clip(src, dest, args.start, args.dur,
                          shrink=not args.full_res)
    after = out.stat().st_size / 1e6
    print(f"  wrote:  {out}  ({after:.1f} MB, {before/max(after,0.01):.0f}x smaller)\n")


if __name__ == "__main__":
    main()
