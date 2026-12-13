"""Command line: python -m vidmaker <command> ..."""

import argparse
import json
import os
import random
import sys

from . import ffmpeg
from . import plan
from .demo import make_samples
from .music import MOODS
from .music import generate as generate_music
from .recipe import RecipeError, auto_recipe, load, normalize
from .render import render


def cmd_render(args):
    recipe = load(args.recipe)
    if args.output:
        recipe["output"] = os.path.abspath(args.output)
    render(recipe, verbose=args.verbose, keep_temp=args.keep_temp)


def _relative(recipe, folder):
    """Make file paths in a normalized recipe relative again for recipe.json."""
    def rel(p):
        return os.path.relpath(p, folder).replace("\\", "/")
    out = {k: v for k, v in recipe.items() if not k.startswith("_")}
    out["output"] = rel(out["output"])
    if out.get("music") and out["music"].get("file"):
        out["music"] = {**out["music"], "file": rel(out["music"]["file"])}
    if not out.get("font"):
        out.pop("font", None)
    segs = []
    for seg in out["segments"]:
        seg = dict(seg)
        if "file" in seg:
            seg["file"] = rel(seg["file"])
        if seg.get("shots"):
            seg["shots"] = [{**s, "file": rel(s["file"])} for s in seg["shots"]]
        segs.append(seg)
    out["segments"] = segs
    return out


def cmd_auto(args):
    folder = os.path.abspath(args.folder)
    output = os.path.abspath(args.output or "final_video.mp4")
    data = auto_recipe(
        folder, title=args.title, subtitle=args.subtitle, max_clip=args.max_clip,
        image_seconds=args.image_seconds, captions=not args.no_captions,
        music=args.music, mood=args.mood, outro=args.outro, output=output,
        hook=not args.no_hook, hook_text=args.hook, smart=not args.no_smart, best=args.best,
    )
    recipe = normalize(data, base_dir=folder)
    if recipe["music"] and recipe["music"].get("generate") and recipe["music"]["seed"] is None:
        # Pick the song now so it is saved in recipe.json and you get the same
        # music when you render again. Change "seed" for a different song.
        recipe["music"]["seed"] = random.randrange(10_000)
    plan.resolve(recipe)

    recipe_path = os.path.join(folder, "recipe.json")
    with open(recipe_path, "w", encoding="utf-8") as f:
        json.dump(_relative(recipe, folder), f, indent=2)
    print(f"Wrote {recipe_path} (edit it and run `python -m vidmaker render` to tweak)")
    if args.dry_run:
        return
    render(recipe, verbose=args.verbose)


def cmd_music(args):
    ffmpeg.require_tools()
    info = generate_music(args.output, args.seconds, args.mood, args.seed)
    print(f"Saved {args.output} ({info['mood']}, {info['bpm']} BPM, seed {info['seed']})")


def cmd_demo(args):
    folder = os.path.abspath(args.folder)
    print(f"Creating sample clips in {folder} ...")
    make_samples(folder, args.verbose)
    args.output = args.output or os.path.join(folder, "final_video.mp4")
    args.title, args.subtitle = "My Science Project", "Class 7B - Demo"
    args.hook, args.no_hook, args.no_smart, args.best = "Will it explode?!", False, False, 3
    args.max_clip, args.image_seconds, args.no_captions = 4.0, 3.0, False
    args.music, args.mood, args.outro, args.dry_run = "ai", args.mood, "Thanks for watching!", False
    cmd_auto(args)


def main(argv=None):
    p = argparse.ArgumentParser(prog="vidmaker", description="Automated video editing for school projects.")
    p.add_argument("-v", "--verbose", action="store_true", help="show the ffmpeg commands")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("render", help="make a video from a recipe.json file")
    r.add_argument("recipe")
    r.add_argument("-o", "--output", help="override the output file")
    r.add_argument("--keep-temp", action="store_true", help="keep the intermediate segment files")
    r.set_defaults(func=cmd_render)

    a = sub.add_parser("auto", help="automatically edit every clip/photo in a folder into a video")
    a.add_argument("folder")
    a.add_argument("-o", "--output", help="output file (default: final_video.mp4)")
    a.add_argument("--title", help="text for the title card")
    a.add_argument("--subtitle", help="smaller text under the title")
    a.add_argument("--hook", metavar="TEXT", help='big text over the opening montage, e.g. "Will it work?!"')
    a.add_argument("--no-hook", action="store_true", help="don't start with a montage of the best moments")
    a.add_argument("--best", type=int, metavar="N", help="keep only the N most interesting clips")
    a.add_argument("--max-clip", type=float, default=6.0,
                   help="seconds to use from each clip - the most interesting part is chosen (0 = all)")
    a.add_argument("--no-smart", action="store_true", help="use the start of each clip instead of its best part")
    a.add_argument("--image-seconds", type=float, default=4.0, help="how long each photo is shown")
    a.add_argument("--music", help='music file, or "ai" to compose music '
                                   "(default: first audio file in the folder, otherwise AI music)")
    a.add_argument("--mood", default="upbeat", choices=sorted(MOODS), help="style of the AI music")
    a.add_argument("--outro", default="The End", help='closing card text ("" for none)')
    a.add_argument("--no-captions", action="store_true", help="don't caption clips with their file names")
    a.add_argument("--dry-run", action="store_true", help="only write recipe.json, don't render")
    a.set_defaults(func=cmd_auto)

    m = sub.add_parser("music", help="compose an AI music track on its own")
    m.add_argument("output", nargs="?", default="ai_music.m4a")
    m.add_argument("--seconds", type=float, default=30)
    m.add_argument("--mood", default="upbeat", choices=sorted(MOODS))
    m.add_argument("--seed", type=int, help="same seed = same song")
    m.set_defaults(func=cmd_music)

    d = sub.add_parser("demo", help="generate sample clips and build a video from them")
    d.add_argument("folder", nargs="?", default="demo_project")
    d.add_argument("-o", "--output")
    d.add_argument("--mood", default="upbeat", choices=sorted(MOODS), help="style of the AI music")
    d.set_defaults(func=cmd_demo)

    args = p.parse_args(argv)
    try:
        args.func(args)
    except (RecipeError, ffmpeg.FFmpegError, FileNotFoundError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
