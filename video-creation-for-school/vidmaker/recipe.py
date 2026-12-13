"""Loading, checking and auto-generating video "recipes".

A recipe is a JSON file that describes the finished video: its size, an
optional music track (a file, or AI-generated), and an ordered list of
segments (hook montage, title cards, video clips and still images). See README.md for the full format.
"""

import json
import os
import re

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}

DEFAULTS = {
    "output": "output.mp4",
    "width": 1280,
    "height": 720,
    "fps": 30,
    "transition": 0.5,
    "font": None,
    "music": None,
    "segments": [],
}

SEGMENT_TYPES = {"title", "clip", "image", "hook"}
AI_MUSIC_WORDS = {"ai", "generate", "auto"}


class RecipeError(ValueError):
    pass


def load(path):
    with open(path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            raise RecipeError(f"{path} is not valid JSON: {e}") from e
    return normalize(data, base_dir=os.path.dirname(os.path.abspath(path)))


def normalize(data, base_dir="."):
    """Fill in defaults, resolve relative paths and check for mistakes."""
    recipe = dict(DEFAULTS)
    recipe.update(data)

    def resolve(p):
        return p if os.path.isabs(p) else os.path.join(base_dir, p)

    for key in ("width", "height", "fps"):
        if not isinstance(recipe[key], int) or recipe[key] <= 0:
            raise RecipeError(f'"{key}" must be a positive whole number')
    # Video encoders need even dimensions.
    recipe["width"] -= recipe["width"] % 2
    recipe["height"] -= recipe["height"] % 2

    recipe["output"] = resolve(recipe["output"])
    if recipe["font"]:
        recipe["font"] = resolve(recipe["font"])

    music = recipe["music"]
    if isinstance(music, str):
        music = {"generate": True} if music.lower() in AI_MUSIC_WORDS else {"file": music}
    if music:
        music = {"volume": 0.3, "fade_out": 2.0, "duck": True, **music}
        if music.get("generate"):
            from .music import MOODS
            music.setdefault("mood", "upbeat")
            music.setdefault("seed", None)
            music.setdefault("beat_sync", True)
            if music["mood"] not in MOODS:
                raise RecipeError(f"Unknown music mood {music['mood']!r}. Choose from: {', '.join(MOODS)}")
        else:
            if "file" not in music:
                raise RecipeError('"music" needs a "file" (or "generate": true for AI music)')
            music["file"] = resolve(music["file"])
            if not os.path.exists(music["file"]):
                raise RecipeError(f"Music file not found: {music['file']}")
    recipe["music"] = music

    if not recipe["segments"]:
        raise RecipeError('The recipe has no "segments"')

    def check_file(i, item, what):
        if "file" not in item:
            raise RecipeError(f'Segment {i}: a {what} needs a "file"')
        item["file"] = resolve(item["file"])
        if not os.path.exists(item["file"]):
            raise RecipeError(f"Segment {i}: file not found: {item['file']}")

    segments = []
    for i, seg in enumerate(recipe["segments"], start=1):
        seg = dict(seg)
        kind = seg.get("type")
        if kind not in SEGMENT_TYPES:
            raise RecipeError(f"Segment {i}: type must be one of {sorted(SEGMENT_TYPES)}")
        if kind in ("clip", "image"):
            check_file(i, seg, kind)
        if kind == "hook":
            seg.setdefault("text", "")
            shots = [dict(s) for s in seg.get("shots") or []]
            for shot in shots:
                check_file(i, shot, "hook shot")
                shot.setdefault("start", 0)
            seg["shots"] = shots
        if kind == "title":
            seg.setdefault("text", "")
            seg.setdefault("duration", 3)
            seg.setdefault("background", "#1e3a8a")
            seg.setdefault("color", "white")
        if kind == "image":
            seg.setdefault("duration", 4)
            seg.setdefault("zoom", True)
        if kind == "clip":
            seg.setdefault("start", 0)
            seg.setdefault("speed", 1.0)
            seg.setdefault("volume", 1.0)
            if not 0.25 <= float(seg["speed"]) <= 4:
                raise RecipeError(f"Segment {i}: speed must be between 0.25 and 4")
            if seg.get("end") is not None and seg["end"] <= seg["start"]:
                raise RecipeError(f'Segment {i}: "end" must be after "start"')
        if kind in ("title", "image") and float(seg["duration"]) <= 0:
            raise RecipeError(f"Segment {i}: duration must be more than 0")
        segments.append(seg)
    recipe["segments"] = segments
    return recipe


def pretty_name(filename):
    """Turn '01_my_science-project.mp4' into 'My science project'.

    A leading number (used to put files in order) is removed.
    """
    stem = os.path.splitext(os.path.basename(filename))[0]
    text = " ".join(stem.replace("_", " ").replace("-", " ").split())
    text = re.sub(r"^\d+[.)]?\s+", "", text) or text
    return text[:1].upper() + text[1:]


def auto_recipe(folder, title=None, subtitle=None, max_clip=8.0, image_seconds=4.0,
                captions=True, music=None, mood="upbeat", outro="The End", output="output.mp4",
                hook=True, hook_text=None, smart=True, best=None, log=print):
    """Build a recipe from every video/image in a folder (sorted by name).

    smart:  use only the most interesting `max_clip` seconds of each clip
    best:   keep only the N most interesting clips (still in folder order)
    hook:   start with a fast montage of the best moments (+ hook_text)
    music:  a file name, "ai" to compose music, or None to use the first
            audio file in the folder (or AI music if there is none)
    """
    files = sorted(
        f for f in os.listdir(folder)
        if os.path.splitext(f)[1].lower() in VIDEO_EXTS | IMAGE_EXTS
        and f != os.path.basename(output)
    )
    if not files:
        raise RecipeError(f"No videos or images found in {folder}")
    videos = [f for f in files if os.path.splitext(f)[1].lower() in VIDEO_EXTS]

    if best and len(videos) > best:
        from . import plan
        log(f"Ranking {len(videos)} clips to keep the best {best}...")
        ranked = sorted(videos, key=lambda f: plan.clip_score(os.path.join(folder, f)), reverse=True)
        dropped = set(ranked[best:])
        for f in sorted(dropped):
            log(f"  leaving out {f} (less going on)")
        files = [f for f in files if f not in dropped]
        videos = [f for f in videos if f not in dropped]

    if music is None:
        tracks = sorted(f for f in os.listdir(folder) if os.path.splitext(f)[1].lower() in AUDIO_EXTS)
        music = tracks[0] if tracks else "ai"

    segments = []
    if hook and videos:
        segments.append({"type": "hook", "text": hook_text or ""})
    if title:
        seg = {"type": "title", "text": title, "duration": 3}
        if subtitle:
            seg["subtitle"] = subtitle
        segments.append(seg)

    for f in files:
        ext = os.path.splitext(f)[1].lower()
        if ext in VIDEO_EXTS:
            seg = {"type": "clip", "file": f, "start": 0}
            if max_clip:
                seg["max_length"] = max_clip
                if smart:
                    seg["highlight"] = True
        else:
            seg = {"type": "image", "file": f, "duration": image_seconds}
        if captions:
            seg["caption"] = pretty_name(f)
        segments.append(seg)

    if outro:
        segments.append({"type": "title", "text": outro, "duration": 2.5, "background": "#111827"})

    recipe = {"output": output, "segments": segments}
    if music:
        if str(music).lower() in AI_MUSIC_WORDS:
            recipe["music"] = {"generate": True, "mood": mood, "volume": 0.3}
        else:
            recipe["music"] = {"file": music, "volume": 0.25}
    return recipe
