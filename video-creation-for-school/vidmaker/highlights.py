"""Find the most interesting moments in a video clip automatically.

Every clip is scanned in small time steps (0.25 s). Each step gets an
"interest" score from:
  * motion  - how much the picture changes from frame to frame
  * sound   - how loud it is compared with the rest of the clip
  * light   - very dark or blank frames are ignored
The best stretch of a clip is the window with the highest total score; the
best single moments across all clips are used for the opening hook.
"""

import re
import subprocess

STEP = 0.25  # seconds per score bin


def _run(args):
    result = subprocess.run(["ffmpeg", "-hide_banner", "-nostats"] + args,
                            capture_output=True, text=True)
    return result.stdout + "\n" + result.stderr


def _video_stats(path, duration):
    fps = 1 / STEP * 2  # two frames per bin
    out = _run(["-i", path, "-an", "-vf",
                f"fps={fps},scale=160:-2,signalstats,metadata=print:file=-",
                "-f", "null", "-"])
    n = max(1, int(duration / STEP) + 1)
    motion, light, counts = [0.0] * n, [0.0] * n, [0] * n
    t = None
    for line in out.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            t = min(n - 1, int(float(m.group(1)) / STEP))
            counts[t] += 1
            continue
        if t is None:
            continue
        if "lavfi.signalstats.YDIF=" in line:
            motion[t] += float(line.split("=")[1])
        elif "lavfi.signalstats.YAVG=" in line:
            light[t] += float(line.split("=")[1])
    for i in range(n):
        if counts[i]:
            motion[i] /= counts[i]
            light[i] /= counts[i]
        elif i:  # no frame landed in this bin: copy the previous one
            motion[i], light[i] = motion[i - 1], light[i - 1]
    return motion, light


def _audio_stats(path, duration):
    n = max(1, int(duration / STEP) + 1)
    out = _run(["-i", path, "-vn", "-af",
                f"aresample=44100,asetnsamples=n={int(44100 * STEP)},astats=metadata=1:reset=1,"
                "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
                "-f", "null", "-"])
    loud = [-90.0] * n
    t = None
    for line in out.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            t = min(n - 1, int(float(m.group(1)) / STEP))
        elif t is not None and "RMS_level=" in line:
            value = line.split("=")[1]
            loud[t] = -90.0 if value.startswith("-inf") else max(-90.0, float(value))
    return loud


def _normalize(values, floor=None):
    real = [v for v in values if floor is None or v > floor] or values
    lo, hi = min(real), max(real)
    if hi - lo < 1e-9:
        return [0.5] * len(values)
    return [max(0.0, (v - lo) / (hi - lo)) for v in values]


def score_clip(path, duration, has_audio=True):
    """Return a list of interest scores (0..1), one per STEP seconds."""
    motion, light = _video_stats(path, duration)
    # Cap huge jumps (hard cuts, camera flashes) so one frame doesn't win everything.
    motion = _normalize([min(m, 40.0) for m in motion])
    if has_audio:
        sound = _normalize(_audio_stats(path, duration), floor=-80)
        scores = [0.55 * m + 0.45 * s for m, s in zip(motion, sound)]
    else:
        scores = motion
    # Ignore black / nearly black frames (lens cap, fade-outs, pocket shots).
    return [0.0 if light[i] < 18 else s for i, s in enumerate(scores)]


def best_window(scores, length):
    """(start, end) in seconds of the highest-scoring window of `length`."""
    w = max(1, int(round(length / STEP)))
    if w >= len(scores):
        return 0.0, len(scores) * STEP
    window = sum(scores[:w])
    best, best_i = window, 0
    for i in range(1, len(scores) - w + 1):
        window += scores[i + w - 1] - scores[i - 1]
        # Prefer earlier windows on ties: small bonus keeps context natural.
        if window > best + 1e-6:
            best, best_i = window, i
    return best_i * STEP, (best_i + w) * STEP


def peak_moments(scores, length, count=3):
    """Best non-overlapping short moments: list of (score, start, end)."""
    w = max(1, int(round(length / STEP)))
    if len(scores) <= w:
        return [(sum(scores), 0.0, len(scores) * STEP)]
    windows = sorted(((sum(scores[i:i + w]), i) for i in range(len(scores) - w + 1)), reverse=True)
    picked = []
    for total, i in windows:
        if all(abs(i - j) >= w for _, j in picked):
            picked.append((total, i))
        if len(picked) == count:
            break
    return [(total / w, i * STEP, (i + w) * STEP) for total, i in picked]
