#!/usr/bin/env python3
"""Go/no-go check. Run this BEFORE committing the weekend to this idea.

    python scripts/smoke_test.py --list-models
    python scripts/smoke_test.py samples/dadi.mp4

It verifies, in order: credentials, the bucket, ffmpeg, Bedrock access, and
finally whether Transcribe can actually understand your recording. That last
one is the real question.
"""
import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import boto3  # noqa: E402
from botocore.exceptions import ClientError, NoCredentialsError  # noqa: E402

from andaaz import config, pipeline, transcribe  # noqa: E402


def check(label: str, fn):
    try:
        detail = fn()
        print(f"  PASS  {label}" + (f" - {detail}" if detail else ""))
        return True
    except Exception as exc:
        print(f"  FAIL  {label}\n        {type(exc).__name__}: {exc}")
        return False


def list_models():
    client = boto3.client("bedrock", region_name=config.AWS_REGION)
    models = client.list_foundation_models()["modelSummaries"]
    print(f"\nModels visible in {config.AWS_REGION}:\n")
    for m in models:
        if "TEXT" in m.get("outputModalities", []):
            print(f"  {m['modelId']}")
    print(
        "\nPaste one into BEDROCK_MODEL_ID in .env.\n"
        "If this list is empty or the model errors at call time, you still need to\n"
        "request model access in the Bedrock console - that can take a few minutes.\n"
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video", nargs="?", help="a short test recording")
    ap.add_argument("--list-models", action="store_true")
    args = ap.parse_args()

    if args.list_models:
        list_models()
        return

    print("\nAndaaz Se - preflight\n")
    ok = True
    ok &= check("AWS credentials", lambda: boto3.client(
        "sts", region_name=config.AWS_REGION).get_caller_identity()["Account"])
    ok &= check("S3 bucket reachable", lambda: (
        boto3.client("s3", region_name=config.AWS_REGION)
        .head_bucket(Bucket=config.require("ANDAAZ_BUCKET", config.BUCKET))
        and config.BUCKET))
    ok &= check("ffmpeg installed", lambda: shutil.which("ffmpeg") or
                (_ for _ in ()).throw(RuntimeError("brew install ffmpeg")))
    ok &= check("Bedrock model configured", lambda: config.require(
        "BEDROCK_MODEL_ID", config.BEDROCK_MODEL_ID))

    if not ok:
        print("\nFix the failures above before going further.\n")
        sys.exit(1)

    if not args.video:
        print("\nPreflight passed. Now run it on a real recording:\n"
              "  python scripts/smoke_test.py samples/dadi.mp4\n")
        return

    video = Path(args.video)
    if not video.exists():
        print(f"\nNo such file: {video}\n")
        sys.exit(1)

    print(f"\nRunning the full pipeline on {video.name}\n")
    recipe = pipeline.run(video, on_progress=lambda m: print(f"  {m}"))

    print(f"\n--- {recipe.title} ---")
    print(f"Language mix: {recipe.transcript_language_mix or 'n/a'}")
    print(f"Ingredients:  {len(recipe.ingredients)} "
          f"({recipe.vague_count} vague)")
    print(f"Steps:        {len(recipe.steps)}")
    print(f"Checkpoints:  {recipe.checkpoint_count}\n")
    print("Judge the TRANSCRIPT quality, not the recipe. If her words came")
    print("through readable, this idea works. If not, use a clip-on mic and")
    print("record again before you decide to switch ideas.\n")


if __name__ == "__main__":
    main()
