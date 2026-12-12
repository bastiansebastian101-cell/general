"""Small helpers around the ffmpeg / ffprobe command-line tools."""

import json
import os
import platform
import shutil
import subprocess


class FFmpegError(RuntimeError):
    pass


def require_tools():
    """Stop with a friendly message if ffmpeg/ffprobe are not installed."""
    missing = [t for t in ("ffmpeg", "ffprobe") if shutil.which(t) is None]
    if missing:
        raise FFmpegError(
            "Missing: " + ", ".join(missing) + ". Install FFmpeg first "
            "(https://ffmpeg.org/download.html) and make sure it is on your PATH."
        )


def run(args, verbose=False):
    """Run an ffmpeg command, raising FFmpegError with its log on failure."""
    cmd = ["ffmpeg", "-hide_banner", "-y", "-loglevel", "info" if verbose else "error"] + args
    if verbose:
        print("  $ " + " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise FFmpegError("ffmpeg failed:\n" + result.stderr.strip()[-2000:])
    return result


def probe(path):
    """Return duration, size and whether the file has audio/video."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise FFmpegError(f"Could not read media file: {path}\n{result.stderr.strip()}")
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration") or 0)
    return {
        "duration": duration,
        "has_video": video is not None,
        "has_audio": audio is not None,
        "width": int(video["width"]) if video else 0,
        "height": int(video["height"]) if video else 0,
    }


_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


def default_font():
    for path in _FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    return None


def filter_path(path):
    """Escape a file path so it can be used inside an ffmpeg filter option."""
    path = os.path.abspath(path).replace("\\", "/")
    if platform.system() == "Windows":
        path = path.replace(":", "\\:")
    return path.replace("'", "\\'")
