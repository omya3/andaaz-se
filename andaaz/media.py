"""ffmpeg wrappers: pull the audio out, and grab frames at the moments that matter."""
import json
import shutil
import subprocess
from pathlib import Path


class FFmpegMissing(RuntimeError):
    pass


def _require_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise FFmpegMissing("ffmpeg not found. Install it with:  brew install ffmpeg")


def duration_seconds(video: Path) -> float:
    _require_ffmpeg()
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_format", str(video)],
        capture_output=True, text=True, check=True,
    )
    return float(json.loads(out.stdout)["format"]["duration"])


def extract_audio(video: Path, dest: Path) -> Path:
    """Transcribe is happiest with 16 kHz mono PCM, and it keeps the upload small."""
    _require_ffmpeg()
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(video),
         "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dest)],
        check=True, capture_output=True,
    )
    return dest


def extract_frame(video: Path, t_seconds: float, dest: Path) -> Path:
    """Grab a single frame.

    This is the heart of the project. When she says "ab aisa dikhna chahiye"
    and waves at the kadhai, the microphone gets nothing useful - but the
    camera already captured the answer. We just have to go and get it.
    """
    _require_ffmpeg()
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        # -ss before -i seeks fast; -frames:v 1 takes exactly one picture.
        ["ffmpeg", "-y", "-ss", f"{max(t_seconds, 0):.2f}", "-i", str(video),
         "-frames:v", "1", "-q:v", "2", str(dest)],
        check=True, capture_output=True,
    )
    return dest
