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


def make_clip(video: Path, dest: Path, start: float = 0.0,
              duration: float = 120.0, shrink: bool = True) -> Path:
    """Cut a short, smaller test clip.

    Transcribe bills by the minute and uploads take time, so iterate on a
    two minute cut rather than the whole video. `shrink` drops it to 720p,
    which is plenty for pulling checkpoint frames.
    """
    _require_ffmpeg()
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-ss", f"{start:.2f}", "-i", str(video),
           "-t", f"{duration:.2f}"]
    if shrink:
        cmd += ["-vf", "scale=-2:720", "-c:v", "libx264", "-crf", "26",
                "-preset", "veryfast"]
    else:
        cmd += ["-c:v", "copy"]
    cmd += ["-c:a", "aac", "-b:a", "128k", str(dest)]
    subprocess.run(cmd, check=True, capture_output=True)
    return dest


# ---------------------------------------------------------------------------
# Inspection and timed decoding
#
# Added for the evidence layer. The rule here is that we never guess a time.
# Either a time comes from the container, or it comes from a sampling
# interval we chose ourselves and label as approximate.
# ---------------------------------------------------------------------------
from dataclasses import dataclass, field  # noqa: E402
from typing import Optional  # noqa: E402


class MediaUnreadable(RuntimeError):
    """The file is not a video we can work with. Raised before any network use."""


@dataclass
class SubtitleTrack:
    index: int
    codec: str
    language: str = "und"
    title: str = ""
    is_image_based: bool = False


@dataclass
class AudioTrack:
    index: int
    codec: str
    language: str = "und"
    channels: int = 0
    title: str = ""


@dataclass
class Probe:
    path: str
    duration_ms: Optional[int] = None
    width: int = 0
    height: int = 0
    rotation: int = 0
    video_codec: str = ""
    video_start_ms: int = 0
    has_video: bool = False
    has_audio: bool = False
    audio_tracks: list[AudioTrack] = field(default_factory=list)
    subtitle_tracks: list[SubtitleTrack] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def display_size(self) -> tuple[int, int]:
        if self.rotation in (90, 270):
            return self.height, self.width
        return self.width, self.height

    @property
    def is_portrait(self) -> bool:
        w, h = self.display_size
        return h > w


_IMAGE_SUBTITLE_CODECS = {"dvd_subtitle", "hdmv_pgs_subtitle", "dvb_subtitle", "xsub"}


def _ffprobe_json(video: Path) -> dict:
    _require_ffmpeg()
    if shutil.which("ffprobe") is None:
        raise FFmpegMissing("ffprobe not found. Install it with:  brew install ffmpeg")
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_streams", "-show_format", str(video)],
        capture_output=True, text=True,
    )
    if out.returncode != 0 or not out.stdout.strip():
        raise MediaUnreadable(
            f"ffprobe could not read this file: {out.stderr.strip()[:200] or 'no output'}"
        )
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError as exc:
        raise MediaUnreadable(f"ffprobe returned something unreadable: {exc}") from exc


def probe(video: Path) -> Probe:
    """What is actually in this file.

    Everything downstream asks this first. A branch that has no stream to
    read is `skipped`, which is a different answer from "found nothing".
    """
    video = Path(video)
    if not video.exists():
        raise MediaUnreadable(f"No such file: {video}")
    if video.stat().st_size == 0:
        raise MediaUnreadable("That file is empty.")

    data = _ffprobe_json(video)
    result = Probe(path=str(video))

    fmt = data.get("format", {})
    if fmt.get("duration"):
        try:
            result.duration_ms = int(round(float(fmt["duration"]) * 1000))
        except (TypeError, ValueError):
            result.warnings.append("container reported no usable duration")

    for stream in data.get("streams", []):
        kind = stream.get("codec_type")
        tags = stream.get("tags", {}) or {}
        language = tags.get("language", "und")

        if kind == "video":
            # Cover art is a single still stored as a video stream. It is not
            # footage and must not be treated as one.
            if (stream.get("disposition", {}) or {}).get("attached_pic"):
                result.warnings.append("ignored an attached cover image")
                continue
            if result.has_video:
                continue
            result.has_video = True
            result.video_codec = stream.get("codec_name", "")
            result.width = int(stream.get("width") or 0)
            result.height = int(stream.get("height") or 0)
            try:
                result.video_start_ms = int(round(float(stream.get("start_time", 0)) * 1000))
            except (TypeError, ValueError):
                result.video_start_ms = 0
            rotation = 0
            if tags.get("rotate"):
                try:
                    rotation = int(float(tags["rotate"]))
                except (TypeError, ValueError):
                    rotation = 0
            for side in stream.get("side_data_list", []) or []:
                if "rotation" in side:
                    try:
                        rotation = int(float(side["rotation"]))
                    except (TypeError, ValueError):
                        pass
            result.rotation = rotation % 360

        elif kind == "audio":
            result.has_audio = True
            result.audio_tracks.append(AudioTrack(
                index=int(stream.get("index", 0)),
                codec=stream.get("codec_name", ""),
                language=language,
                channels=int(stream.get("channels") or 0),
                title=tags.get("title", ""),
            ))

        elif kind == "subtitle":
            codec = stream.get("codec_name", "")
            result.subtitle_tracks.append(SubtitleTrack(
                index=int(stream.get("index", 0)),
                codec=codec,
                language=language,
                title=tags.get("title", ""),
                is_image_based=codec in _IMAGE_SUBTITLE_CODECS,
            ))

    if not result.has_video:
        raise MediaUnreadable(
            "No video stream in this file. Andaaz Se needs the picture, not "
            "just the sound."
        )
    if not result.duration_ms:
        raise MediaUnreadable("That file has no readable duration.")
    return result


@dataclass
class Frame:
    """One decoded still, and when it happened."""
    id: str
    index: int
    time_ms: int
    path: str
    approximate_time: bool = True


def decode_frames(video: Path, dest_dir: Path, fps: float = 2.0,
                  long_edge: int = 960, start_ms: int = 0,
                  duration_ms: Optional[int] = None) -> list[Frame]:
    """Decode the whole clip once at a fixed rate.

    One sequential decode beats hundreds of seeks, and it gives every frame a
    position we can state exactly: index / fps. That interval is ours, not the
    container's, so every Frame is marked `approximate_time=True` and nothing
    downstream may pretend otherwise.
    """
    _require_ffmpeg()
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for stale in dest_dir.glob("f*.jpg"):
        stale.unlink()

    cmd = ["ffmpeg", "-y", "-v", "error"]
    if start_ms:
        cmd += ["-ss", f"{start_ms / 1000:.3f}"]
    cmd += ["-i", str(video)]
    if duration_ms:
        cmd += ["-t", f"{duration_ms / 1000:.3f}"]
    cmd += [
        "-vf", f"fps=fps={fps}:round=up,scale={long_edge}:-2:force_original_aspect_ratio=decrease",
        "-q:v", "2", "-an", "-sn",
        str(dest_dir / "f%05d.jpg"),
    ]
    out = subprocess.run(cmd, capture_output=True, text=True)
    files = sorted(dest_dir.glob("f*.jpg"))
    if out.returncode != 0 and not files:
        raise MediaUnreadable(f"Could not decode frames: {out.stderr.strip()[:200]}")

    frames: list[Frame] = []
    for path in files:
        # ffmpeg numbers from 1; our index counts from zero so that
        # index / fps is the offset from the start of the decoded range.
        index = int(path.stem[1:]) - 1
        frames.append(Frame(
            id=f"f{index:05d}",
            index=index,
            time_ms=start_ms + int(round(index * 1000.0 / fps)),
            path=str(path),
            approximate_time=True,
        ))
    return frames


def extract_frame_ms(video: Path, time_ms: int, dest: Path) -> Path:
    """One frame at full resolution, for showing the cook what we saw."""
    return extract_frame(video, max(time_ms, 0) / 1000.0, dest)


def extract_subtitle_track(video: Path, track_index: int, dest: Path) -> Path:
    """Pull one embedded text subtitle track out as SRT, timings intact."""
    _require_ffmpeg()
    dest.parent.mkdir(parents=True, exist_ok=True)
    out = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(video),
         "-map", f"0:{track_index}", "-c:s", "srt", str(dest)],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise MediaUnreadable(
            f"Could not extract subtitle track {track_index}: "
            f"{out.stderr.strip()[:200]}"
        )
    return dest
