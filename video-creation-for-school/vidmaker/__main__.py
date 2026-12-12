"""Command line: python -m vidmaker <command> ..."""

import argparse
import json
import os
import sys

from . import ffmpeg
from .demo import make_samples
from .recipe import RecipeError, auto_recipe, load, normalize
from .render import render


def cmd_render(args):
    recipe = load(args.recipe)
    if args.output:
        recipe["output"] = os.path.abspath(args.output)
    render(recipe, verbose=args.verbose, keep_temp=args.keep_temp)


def cmd_auto(args):
    folder = os.path.abspath(args.folder)
    output = args.output or "final_video.mp4"
    recipe = auto_recipe(
        folder, title=args.title, subtitle=args.subtitle, max_clip=args.max_clip,
        image_seconds=args.image_seconds, captions=not args.no_captions,
        music=args.music, outro=args.outro, output=os.path.abspath(output),
    )
    recipe_path = os.path.join(folder, "recipe.json")
    with open(recipe_path, "w", encoding="utf-8") as f:
        json.dump(recipe, f, indent=2)
    print(f"Wrote {recipe_path} (edit it and run `python -m vidmaker render` to tweak)")
    if args.dry_run:
        return
    render(normalize(recipe, base_dir=folder), verbose=args.verbose)


def cmd_demo(args):
    folder = os.path.abspath(args.folder)
    print(f"Creating sample clips in {folder} ...")
    make_samples(folder, args.verbose)
    args.title, args.subtitle = "My Science Project", "Class 7B - Demo"
    args.output = args.output or os.path.join(folder, "final_video.mp4")
    args.max_clip, args.image_seconds, args.no_captions = 4.0, 3.0, False
    args.music, args.outro, args.dry_run = None, "Thanks for watching!", False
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

    a = sub.add_parser("auto", help="make a video from every clip/photo in a folder")
    a.add_argument("folder")
    a.add_argument("-o", "--output", help="output file (default: final_video.mp4)")
    a.add_argument("--title", help="text for the opening title card")
    a.add_argument("--subtitle", help="smaller text under the title")
    a.add_argument("--max-clip", type=float, default=8.0, help="longest seconds to use from each clip (0 = all)")
    a.add_argument("--image-seconds", type=float, default=4.0, help="how long each photo is shown")
    a.add_argument("--music", help="music file (default: first audio file in the folder)")
    a.add_argument("--outro", default="The End", help='closing card text ("" for none)')
    a.add_argument("--no-captions", action="store_true", help="don't caption clips with their file names")
    a.add_argument("--dry-run", action="store_true", help="only write recipe.json, don't render")
    a.set_defaults(func=cmd_auto)

    d = sub.add_parser("demo", help="generate sample clips and build a video from them")
    d.add_argument("folder", nargs="?", default="demo_project")
    d.add_argument("-o", "--output")
    d.set_defaults(func=cmd_demo)

    args = p.parse_args(argv)
    try:
        args.func(args)
    except (RecipeError, ffmpeg.FFmpegError, FileNotFoundError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
