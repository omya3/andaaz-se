#!/usr/bin/env python3
"""Go/no-go check.

    python scripts/smoke_test.py --offline            nothing leaves the machine
    python scripts/smoke_test.py --offline CLIP.mp4   ...and read a real clip
    python scripts/smoke_test.py --list-models        what your account has
    python scripts/smoke_test.py CLIP.mp4             a full run

--offline checks only what runs here: ffmpeg, ffprobe, Tesseract and its
language packs. It makes no network call, creates no bucket and bills
nothing, so it is safe to run before an AWS account exists - which is the
point, because the local branches are most of the app.

Without --offline it also checks credentials, the bucket and Bedrock. A model
id sitting in .env proves nothing about whether inference works; neither does
the model list. Only a call does, so there is a separate --probe-model for
that, and it sends one tiny generated image and nothing else.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from andaaz import captions, config, media, pipeline  # noqa: E402


def check(label: str, run) -> bool:
    try:
        detail = run()
        print(f"  PASS  {label}" + (f"  ({detail})" if detail else ""))
        return True
    except Exception as exc:
        print(f"  FAIL  {label}\n        {type(exc).__name__}: {exc}")
        return False


def local_checks() -> bool:
    print("\nLocal capability\n")
    caps = config.capabilities()
    ok = True
    for name in ("ffmpeg", "ffprobe"):
        ok &= check(name, lambda n=name: _need(caps[n]))
    ok &= check("tesseract", lambda: _need(caps["ocr"]))
    packs = captions.languages()
    print(f"        language packs installed: {', '.join(packs) or 'none'}")
    for wanted in config.OCR_LANGUAGES:
        if wanted not in packs:
            print(f"        NOTE  '{wanted}' is not installed. Text in that "
                  f"script will be reported as unread, never guessed.")
    return ok


def _need(capability) -> str:
    if not capability.available:
        raise RuntimeError(f"{capability.reason}. {capability.detail}")
    return capability.detail


def cloud_checks() -> bool:
    print("\nCloud capability\n")
    caps = config.capabilities()
    ok = True
    ok &= check("AWS credentials", lambda: _need(caps["credentials"]))
    if not caps["credentials"]:
        print("\n        Everything below needs these. The local branches "
              "do not.\n")
        return False

    import boto3
    ok &= check("account reachable", lambda: boto3.client(
        "sts", region_name=config.AWS_REGION).get_caller_identity()["Account"])
    if config.BUCKET:
        ok &= check("S3 bucket", lambda: (
            boto3.client("s3", region_name=config.AWS_REGION)
            .head_bucket(Bucket=config.BUCKET) or config.BUCKET))
    else:
        print("  SKIP  S3 bucket - not set. Only audio jobs need it.")
    for key, label in (("BEDROCK_MODEL_ID", "text model"),
                       ("BEDROCK_VISION_MODEL_ID", "image model")):
        value = getattr(config, key)
        print(f"  {'SET ' if value else 'SKIP'}  {label}"
              f"{f' = {value}' if value else ' - not configured'}")
    print("\n  A configured model id is not proof that inference works.")
    print("  Run with --probe-model to find out, which costs one small call.")
    return ok


def probe_model() -> bool:
    """One tiny generated image, to find out whether the model answers."""
    import base64
    import io

    import boto3
    from PIL import Image

    model = config.BEDROCK_VISION_MODEL_ID or config.BEDROCK_MODEL_ID
    if not model:
        print("\n  No model configured. Set BEDROCK_VISION_MODEL_ID in .env.\n")
        return False
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), (200, 200, 200)).save(buffer, format="JPEG")
    client = boto3.client("bedrock-runtime", region_name=config.AWS_REGION)
    print(f"\nProbing {model} in {config.AWS_REGION} with one 64x64 image.")
    try:
        answer = client.converse(
            modelId=model,
            messages=[{"role": "user", "content": [
                {"image": {"format": "jpeg",
                           "source": {"bytes": buffer.getvalue()}}},
                {"text": "Reply with the single word: ok"},
            ]}],
            inferenceConfig={"maxTokens": 16},
        )
        text = "".join(block.get("text", "") for block
                       in answer["output"]["message"]["content"])
        print(f"  PASS  the model answered: {text.strip()[:40]!r}")
        return True
    except Exception as exc:
        print(f"  FAIL  {type(exc).__name__}: {str(exc)[:200]}")
        print("\n  A model listed in the console is not a model you can call. "
              "Request access to it, and check the region.")
        return False


def list_models() -> None:
    import boto3
    client = boto3.client("bedrock", region_name=config.AWS_REGION)
    models = client.list_foundation_models()["modelSummaries"]
    print(f"\nOn-demand models visible in {config.AWS_REGION}:\n")
    for model in models:
        modalities = set(model.get("inputModalities", []))
        if "ON_DEMAND" not in model.get("inferenceTypesSupported", []):
            continue
        tag = "image+text" if "IMAGE" in modalities else "text"
        print(f"  [{tag:10}] {model['modelId']}")
    print("\nVisible is not the same as enabled. Request access in the Bedrock\n"
          "console, then confirm with --probe-model.\n")


def read_clip(video: Path, allow_cloud: bool) -> bool:
    if not video.exists():
        print(f"\nNo such file: {video}\n")
        return False
    print(f"\nReading {video.name}"
          f"{'' if allow_cloud else ' - locally, nothing uploaded'}\n")
    run = pipeline.preview(video, on_progress=lambda m: print(f"    {m}"),
                           allow_cloud=allow_cloud)

    print(f"\n  result       {run.result_kind}"
          f"{f' - {run.reason}' if run.reason else ''}")
    for name, branch in run.branches.items():
        print(f"  {name:12} {branch.state}"
              f"{f' - {branch.reason}' if branch.reason else ''}")
    print(f"\n  evidence     {len(run.evidence)} records")
    print(f"  steps        {len(run.events)}")
    print(f"  quantities   {run.published_quantities} published, "
          f"{len(run.questions)} still open")
    print(f"  photos       {run.photo_count}")
    if run.questions:
        print("\n  Open questions:")
        for question in run.questions:
            print(f"    {question.prompt}")
    for warning in run.warnings:
        print(f"\n  NOTE  {warning}")
    print(f"\n  Everything written to {run.workdir}\n")
    return run.result_kind not in ("error",)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", nargs="?", type=Path)
    parser.add_argument("--offline", action="store_true",
                        help="local checks only; makes no network call")
    parser.add_argument("--list-models", action="store_true")
    parser.add_argument("--probe-model", action="store_true",
                        help="one real image call, to prove the model answers")
    args = parser.parse_args()

    if args.list_models:
        list_models()
        return 0
    if args.probe_model:
        return 0 if probe_model() else 1

    print("\nAndaaz Se - preflight")
    ok = local_checks()
    if not args.offline:
        cloud_checks()

    if args.video:
        ok &= read_clip(args.video, allow_cloud=not args.offline)
    elif ok:
        print("\nThe local branches are ready. Try them on a clip:\n"
              "  python scripts/smoke_test.py --offline samples/sambar_clip.mp4\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
