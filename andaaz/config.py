"""Central config. Everything is read from the environment (see .env.example)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
BUCKET = os.getenv("ANDAAZ_BUCKET", "")
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "")
LANGUAGES = [s.strip() for s in os.getenv("ANDAAZ_LANGUAGES", "hi-IN,en-IN").split(",") if s.strip()]

SAMPLES_DIR = ROOT / "samples"
OUT_DIR = ROOT / "out"
OUT_DIR.mkdir(exist_ok=True)


def require(name: str, value: str) -> str:
    if not value:
        raise RuntimeError(
            f"{name} is not set. Run `aws configure`, then "
            f"`python scripts/setup_aws.py` to create the bucket and write .env."
        )
    return value


def missing() -> list[str]:
    """What is still unconfigured. Checked before any slow work starts."""
    gaps = []
    if not BUCKET:
        gaps.append("ANDAAZ_BUCKET")
    if not BEDROCK_MODEL_ID:
        gaps.append("BEDROCK_MODEL_ID")
    return gaps
