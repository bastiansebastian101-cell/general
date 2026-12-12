"""Loading, checking and auto-generating video "recipes".

A recipe is a JSON file that describes the finished video: its size, an
optional music track, and an ordered list of segments (title cards, video
clips and still images). See README.md for the full format.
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

SEGMENT_TYPES = {"title", "clip", "image"}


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
        music = {"file": music}
    if music:
        if "file" not in music:
            raise RecipeError('"music" needs a "file"')
        music = {"volume": 0.25, "fade_out": 2.0, "duck": True, **music}
        music["file"] = resolve(music["file"])
        if not os.path.exists(music["file"]):
            raise RecipeError(f"Music file not found: {music['file']}")
    recipe["music"] = music

    if not recipe["segments"]:
        raise RecipeError('The recipe has no "segments"')

    segments = []
    for i, seg in enumerate(recipe["segments"], start=1):
        seg = dict(seg)
        kind = seg.get("type")
        if kind not in SEGMENT_TYPES:
            raise RecipeError(f"Segment {i}: type must be one of {sorted(SEGMENT_TYPES)}")
        if kind in ("clip", "image"):
            if "file" not in seg:
                raise RecipeError(f'Segment {i}: a {kind} needs a "file"')
            seg["file"] = resolve(seg["file"])
            if not os.path.exists(seg["file"]):
                raise RecipeError(f"Segment {i}: file not found: {seg['file']}")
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
        if kind != "clip" and float(seg["duration"]) <= 0:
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
                captions=True, music=None, outro="The End", output="output.mp4"):
    """Build a recipe from every video/image in a folder (sorted by name)."""
    files = sorted(
        f for f in os.listdir(folder)
        if os.path.splitext(f)[1].lower() in VIDEO_EXTS | IMAGE_EXTS
        and f != os.path.basename(output)
    )
    if not files:
        raise RecipeError(f"No videos or images found in {folder}")

    if music is None:
        tracks = sorted(f for f in os.listdir(folder) if os.path.splitext(f)[1].lower() in AUDIO_EXTS)
        music = tracks[0] if tracks else None

    segments = []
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
        else:
            seg = {"type": "image", "file": f, "duration": image_seconds}
        if captions:
            seg["caption"] = pretty_name(f)
        segments.append(seg)

    if outro:
        segments.append({"type": "title", "text": outro, "duration": 2.5, "background": "#111827"})

    recipe = {"output": output, "segments": segments}
    if music:
        recipe["music"] = {"file": music, "volume": 0.25}
    return recipe
