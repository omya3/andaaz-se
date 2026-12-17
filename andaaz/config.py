"""Central config, and an honest account of what this machine can do.

The old version had one gate: if the S3 bucket was unset, nothing ran. That
is wrong in both directions. It blocked the text and frame work, which needs
no account at all, and it implied that having a bucket meant transcription
would work.

What replaced it is a capability per branch. Each reader is asked separately
whether it can run, and a branch that cannot is recorded as unavailable with
a reason - never as a branch that looked and found nothing.
"""
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
BUCKET = os.getenv("ANDAAZ_BUCKET", "")
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "")
BEDROCK_VISION_MODEL_ID = os.getenv("BEDROCK_VISION_MODEL_ID", "")
LANGUAGES = [s.strip() for s in os.getenv("ANDAAZ_LANGUAGES", "hi-IN,en-IN").split(",") if s.strip()]
OCR_LANGUAGES = [s.strip() for s in os.getenv("ANDAAZ_OCR_LANGS", "eng").split(",") if s.strip()]

# Demo boundaries. Both are suggestions for a weekend build, not limits of
# the method; raise them once real runs have been measured.
MAX_INPUT_MB = int(os.getenv("ANDAAZ_MAX_MB", "200"))
MAX_MINUTES = float(os.getenv("ANDAAZ_MAX_MINUTES", "15"))

# Frame sampling. 2 fps over a two minute clip is 240 frames, which one
# sequential decode produces in a couple of seconds.
# How long a transcription job may take before we stop waiting on it. The
# job is not cancelled - it is left alone and reported, because the one
# thing worse than waiting is resubmitting and paying twice.
SPEECH_TIMEOUT = float(os.getenv("ANDAAZ_SPEECH_TIMEOUT", "240"))
# A whole run's budget. Past this, remaining branches are skipped and say
# so. A demo that hangs is a demo that did not happen.
RUN_DEADLINE = float(os.getenv("ANDAAZ_RUN_DEADLINE", "420"))

SCAN_FPS = float(os.getenv("ANDAAZ_SCAN_FPS", "2"))
SCAN_LONG_EDGE = int(os.getenv("ANDAAZ_SCAN_LONG_EDGE", "960"))

SAMPLES_DIR = ROOT / "samples"
OUT_DIR = ROOT / "out"
OUT_DIR.mkdir(exist_ok=True)


@dataclass
class Capability:
    name: str
    available: bool
    reason: str = ""
    detail: str = ""

    def __bool__(self) -> bool:
        return self.available


def _tool(name: str, install: str) -> Capability:
    found = shutil.which(name)
    if found:
        return Capability(name, True, detail=found)
    return Capability(name, False, reason=f"{name} is not installed", detail=install)


def _ocr() -> Capability:
    tool = _tool("tesseract", "brew install tesseract")
    if not tool.available:
        return Capability("ocr", False, reason=tool.reason, detail=tool.detail)
    from . import captions
    have = captions.languages()
    missing_packs = [p for p in OCR_LANGUAGES if p not in have]
    if missing_packs:
        return Capability(
            "ocr", True,
            reason=f"no language data for {', '.join(missing_packs)}",
            detail=f"installed: {', '.join(have)}",
        )
    return Capability("ocr", True, detail=f"installed: {', '.join(have)}")


def _credentials() -> Capability:
    """Are there AWS credentials at all? Asked without making a network call."""
    try:
        import boto3
    except ImportError:
        return Capability("aws credentials", False, reason="boto3 is not installed")
    try:
        found = boto3.Session().get_credentials()
    except Exception as exc:  # a broken profile should not crash the app
        return Capability("aws credentials", False, reason=str(exc)[:120])
    if found is None:
        return Capability("aws credentials", False,
                          reason="none found", detail="run `aws configure`")
    return Capability("aws credentials", True, detail=f"region {AWS_REGION}")


def capabilities() -> dict[str, Capability]:
    """What each branch can do right now.

    Nothing here calls out to a service. It answers "could this branch even
    start", which is what the UI needs before the user picks anything.
    """
    creds = _credentials()
    out = {
        "ffmpeg": _tool("ffmpeg", "brew install ffmpeg"),
        "ffprobe": _tool("ffprobe", "brew install ffmpeg"),
        "ocr": _ocr(),
        "credentials": creds,
    }
    out["speech"] = Capability(
        "speech", bool(creds and BUCKET),
        reason="" if creds and BUCKET else (
            creds.reason or "ANDAAZ_BUCKET is not set"),
        detail="Amazon Transcribe, via a private S3 bucket",
    )
    out["vision"] = Capability(
        "vision", bool(creds and (BEDROCK_VISION_MODEL_ID or BEDROCK_MODEL_ID)),
        reason="" if creds and (BEDROCK_VISION_MODEL_ID or BEDROCK_MODEL_ID)
        else (creds.reason or "BEDROCK_VISION_MODEL_ID is not set"),
        detail="Amazon Bedrock, image capable model",
    )
    out["assembly"] = Capability(
        "assembly", bool(creds and BEDROCK_MODEL_ID),
        reason="" if creds and BEDROCK_MODEL_ID
        else (creds.reason or "BEDROCK_MODEL_ID is not set"),
        detail="Amazon Bedrock, text model",
    )
    return out


def local_only() -> bool:
    """True when nothing cloud-shaped is configured. Not an error."""
    caps = capabilities()
    return not (caps["speech"] or caps["vision"] or caps["assembly"])


def require(name: str, value: str) -> str:
    if not value:
        raise RuntimeError(
            f"{name} is not set. Run `aws configure`, then "
            f"`python scripts/setup_aws.py` to create the bucket and write .env."
        )
    return value


def missing() -> list[str]:
    """Cloud settings that are still unset.

    Kept for the scripts that report setup state. It is no longer a gate:
    the local preview runs with every one of these missing.
    """
    gaps = []
    if not BUCKET:
        gaps.append("ANDAAZ_BUCKET")
    if not BEDROCK_MODEL_ID:
        gaps.append("BEDROCK_MODEL_ID")
    return gaps
