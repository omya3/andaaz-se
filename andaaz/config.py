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
            f"{name} is not set. Copy .env.example to .env and fill it in."
        )
    return value
