"""The automatic editor: decides WHAT goes into the video.

* For clips marked ``"highlight": true`` it finds the best stretch of
  ``max_length`` seconds and writes the exact start/end into the recipe.
* For a ``hook`` segment without ``shots`` it collects the most exciting short
  moments from different clips to make a fast opening montage.

The results are written back into the recipe so you can see (and change)
every decision the editor made.
"""

from . import ffmpeg, highlights

_cache = {}


def analyze(path):
    """Probe + score a clip once; results are cached for the whole run."""
    if path not in _cache:
        info = ffmpeg.probe(path)
        scores = highlights.score_clip(path, info["duration"], info["has_audio"]) if info["has_video"] else []
        _cache[path] = (info, scores)
    return _cache[path]


def clip_score(path):
    """Average interest of a clip's best 5 seconds (used to rank clips)."""
    _, scores = analyze(path)
    if not scores:
        return 0.0
    start, end = highlights.best_window(scores, 5.0)
    window = scores[int(start / highlights.STEP):int(end / highlights.STEP)] or scores
    return sum(window) / len(window)


def pick_highlight(seg, log=print):
    info, scores = analyze(seg["file"])
    length = float(seg.get("max_length") or 8.0)
    start, end = highlights.best_window(scores, length)
    end = min(end, info["duration"])
    seg.update(start=round(start, 2), end=round(end, 2))
    seg.pop("highlight", None)
    seg.pop("max_length", None)
    log(f"  best part of {_name(seg['file'])}: {start:.1f}s - {end:.1f}s")


def pick_hook_shots(files, count=4, shot_length=1.0, log=print):
    """Best short moment of each clip, then the top `count` across clips."""
    moments = []
    for f in files:
        info, scores = analyze(f)
        if not scores:
            continue
        score, start, end = highlights.peak_moments(scores, shot_length, 1)[0]
        moments.append((score, f, start, min(end, info["duration"])))
    moments.sort(reverse=True)
    chosen = moments[:count]
    if len(chosen) < count and moments:
        # Few clips: take extra moments from the best clip.
        f = moments[0][1]
        _, scores = analyze(f)
        for score, start, end in highlights.peak_moments(scores, shot_length, count)[1:]:
            if len(chosen) < count:
                chosen.append((score, f, start, end))
    # The biggest moment goes LAST so the hook ends on its peak.
    chosen.sort(key=lambda m: m[0])
    shots = [{"file": f, "start": round(s, 2), "end": round(e, 2)} for _, f, s, e in chosen]
    for shot in shots:
        log(f"  hook shot: {_name(shot['file'])} {shot['start']:.1f}s - {shot['end']:.1f}s")
    return shots


def resolve(recipe, log=print):
    """Fill in every automatic decision in a normalized recipe (in place)."""
    segments = recipe["segments"]
    needs_work = any(s.get("highlight") for s in segments) or any(
        s["type"] == "hook" and not s.get("shots") for s in segments)
    if not needs_work:
        return recipe
    log("Finding the best moments in your clips...")
    for seg in segments:
        if seg["type"] == "clip" and seg.get("highlight"):
            pick_highlight(seg, log)
    clip_files = list(dict.fromkeys(s["file"] for s in segments if s["type"] == "clip"))
    for seg in segments:
        if seg["type"] == "hook" and not seg.get("shots"):
            if not clip_files:
                raise ffmpeg.FFmpegError("A hook needs video clips to choose from")
            seg["shots"] = pick_hook_shots(clip_files, int(seg.get("count", 4)),
                                           float(seg.get("shot_length", 1.0)), log)
    return recipe


def _name(path):
    return path.replace("\\", "/").rsplit("/", 1)[-1]
