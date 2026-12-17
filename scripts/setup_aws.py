#!/usr/bin/env python3
"""One-shot AWS setup. Run this AFTER `aws configure`.

Creates the S3 bucket, writes .env, and reports which Bedrock models your
account can actually call.

    python scripts/setup_aws.py
    python scripts/setup_aws.py --bucket my-own-name --region ap-south-1
"""
import argparse
import random
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import boto3
from botocore.exceptions import ClientError, NoCredentialsError

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"


def fail(msg: str) -> None:
    print(f"\n  {msg}\n")
    sys.exit(1)


def identity(region: str) -> dict:
    try:
        return boto3.client("sts", region_name=region).get_caller_identity()
    except NoCredentialsError:
        fail("No AWS credentials found. Run `aws configure` first.")
    except ClientError as exc:
        fail(f"Credentials are set but rejected: {exc}")


def ensure_bucket(name: str, region: str) -> str:
    s3 = boto3.client("s3", region_name=region)
    try:
        s3.head_bucket(Bucket=name)
        print(f"  bucket already exists: {name}")
        return name
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        if code not in ("404", "NoSuchBucket", "403"):
            fail(f"Could not check bucket {name}: {exc}")
        if code == "403":
            fail(f"Bucket name {name} is taken by someone else. "
                 f"Re-run with --bucket <something-unique>.")

    kwargs = {"Bucket": name}
    # us-east-1 is the one region that rejects an explicit LocationConstraint.
    if region != "us-east-1":
        kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
    try:
        s3.create_bucket(**kwargs)
    except ClientError as exc:
        fail(f"Could not create bucket: {exc}")

    # Nothing here is meant to be public. Lock it down explicitly.
    s3.put_public_access_block(
        Bucket=name,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True, "IgnorePublicAcls": True,
            "BlockPublicPolicy": True, "RestrictPublicBuckets": True,
        },
    )
    print(f"  created bucket: {name}  (public access blocked)")
    return name


def text_models(region: str) -> list[str]:
    try:
        client = boto3.client("bedrock", region_name=region)
        return [
            m["modelId"] for m in client.list_foundation_models()["modelSummaries"]
            if "TEXT" in m.get("outputModalities", [])
            and "ON_DEMAND" in m.get("inferenceTypesSupported", [])
        ]
    except ClientError as exc:
        print(f"  could not list Bedrock models: {exc}")
        return []


def write_env(bucket: str, region: str, model: str) -> None:
    body = (
        f"AWS_REGION={region}\n"
        f"ANDAAZ_BUCKET={bucket}\n"
        f"BEDROCK_MODEL_ID={model}\n"
        f"ANDAAZ_LANGUAGES=hi-IN,en-IN\n"
    )
    ENV.write_text(body)
    print(f"\n  wrote {ENV}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", default="ap-south-1")
    ap.add_argument("--bucket", default=None)
    args = ap.parse_args()

    print("\nAndaaz Se - AWS setup\n")

    ident = identity(args.region)
    print(f"  account: {ident['Account']}")
    print(f"  arn:     {ident['Arn']}")

    suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    bucket = args.bucket or f"andaaz-se-{suffix}"
    bucket = ensure_bucket(bucket, args.region)

    models = text_models(args.region)
    chosen = ""
    if models:
        # Prefer a Claude model if one is available, else take the first.
        claude = [m for m in models if "anthropic" in m.lower()]
        chosen = (claude or models)[0]
        print(f"\n  {len(models)} on-demand text models visible")
        print(f"  picked: {chosen}")
        if len(models) > 1:
            print("  others:")
            for m in models[:12]:
                if m != chosen:
                    print(f"    {m}")
    else:
        print("\n  No Bedrock models visible yet.")
        print("  Open the Bedrock console -> Model access -> enable a text model,")
        print("  then re-run this script. Approval is usually quick but not instant.")

    write_env(bucket, args.region, chosen)

    print("\n  Next:")
    print("    python scripts/smoke_test.py")
    if not chosen:
        print("    (will fail on Bedrock until you enable model access)")
    print()


if __name__ == "__main__":
    main()
