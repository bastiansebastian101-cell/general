# Video Creation for School 🎬

An **automated video editor** for school projects. Put your clips and photos in a
folder, run one command, and get a finished video with:

- a **title card** at the start and a closing card at the end
- every clip **trimmed**, resized to the same frame (phone videos get black bars),
  and joined in order
- **photos** shown as slides with a slow zoom ("Ken Burns" effect)
- **captions** on each clip
- smooth **fade transitions**
- **background music** that loops, fades out at the end, and automatically gets
  quieter when someone is talking in a clip ("ducking")

It is written in plain Python (no extra packages) and uses [FFmpeg](https://ffmpeg.org)
to do the actual video work.

## Setup

1. Install **Python 3.8+**.
2. Install **FFmpeg** and check that `ffmpeg -version` works in a terminal:
   - Windows: `winget install ffmpeg`
   - macOS: `brew install ffmpeg`
   - Linux: `sudo apt install ffmpeg`
3. Open a terminal in this `video-creation-for-school` folder.

## Try it in 10 seconds

```bash
python -m vidmaker demo
```

This creates sample clips in `demo_project/` and builds
`demo_project/final_video.mp4` from them.

## Make a video from your own clips (automatic mode)

1. Put your videos (`.mp4 .mov .mkv .avi .webm`) and photos (`.jpg .png ...`) in one folder.
   They are used **in alphabetical order**, so name them `01_intro.mp4`, `02_experiment.mp4`, ...
2. Optionally add a music file (`.mp3 .m4a .wav ...`) to the same folder.
3. Run:

```bash
python -m vidmaker auto my_clips --title "How Plants Grow" --subtitle "Class 7B" -o plants.mp4
```

Captions are made from the file names (`02_watering_the_seeds.mp4` → "Watering the seeds").

Useful options:

| Option | What it does |
| --- | --- |
| `--max-clip 8` | use at most 8 seconds of each video (`0` = whole clip) |
| `--image-seconds 4` | how long each photo is shown |
| `--music song.mp3` | choose the music file |
| `--outro "Thanks!"` | text of the closing card (`""` for none) |
| `--no-captions` | don't add captions |
| `--dry-run` | only write `recipe.json`, don't make the video |

Automatic mode also saves a **`recipe.json`** in your folder. Edit it to fine-tune the
video and render it again:

```bash
python -m vidmaker render my_clips/recipe.json
```

## Recipes: full control

A recipe is a JSON file describing the video from start to finish. File paths are
relative to the recipe file. See [`examples/recipe.json`](examples/recipe.json)
(run `python -m vidmaker demo examples/clips` first to create its sample clips).

```json
{
  "output": "my_project_video.mp4",
  "width": 1280, "height": 720, "fps": 30,
  "transition": 0.5,
  "music": { "file": "music.mp3", "volume": 0.25, "fade_out": 2, "duck": true },
  "segments": [
    { "type": "title", "text": "How Plants Grow", "subtitle": "Class 7B", "duration": 3 },
    { "type": "clip", "file": "day1.mp4", "start": 1, "end": 5, "caption": "Day 1" },
    { "type": "clip", "file": "week1.mp4", "speed": 2, "caption": "One week later (2x)" },
    { "type": "image", "file": "team.jpg", "duration": 4, "caption": "Our team" },
    { "type": "title", "text": "Thanks for watching!", "background": "#111827" }
  ]
}
```

### Settings

| Key | Default | Meaning |
| --- | --- | --- |
| `output` | `output.mp4` | file to create |
| `width`, `height` | `1280`, `720` | video size (use `1080`, `1920` for a vertical/TikTok-style video) |
| `fps` | `30` | frames per second |
| `transition` | `0.5` | seconds of fade in/out on every segment (`0` = hard cuts) |
| `font` | auto | path to a `.ttf` font file for all text |
| `music` | none | a file name, or `{file, volume, fade_out, duck}` |

### Segment types

**`title`** – coloured card with big text
`text`, `subtitle`, `duration` (3), `background` (`#1e3a8a`, any colour name or hex), `color` (`white`)

**`clip`** – part of a video
`file`, `start` (0), `end` (end of video), `max_length`, `speed` (0.25–4),
`volume` (1.0; `0` = mute), `caption`, `caption_position` (`bottom`/`top`)

**`image`** – a photo
`file`, `duration` (4), `zoom` (true), `caption`, `caption_position`

## How it works

1. Each segment is rendered on its own into a temporary file with the same size,
   frame rate and audio format, with its caption and fades already applied
   (`vidmaker/render.py`).
2. The segments are joined end-to-end without re-encoding (FFmpeg *concat*).
3. Music is looped, trimmed, faded out and mixed in. With `"duck": true` a
   *sidechain compressor* lowers the music whenever the clips have sound.

Add `-v` before the command (`python -m vidmaker -v auto ...`) to see every FFmpeg
command that is run — a good way to learn how FFmpeg works.

## Project layout

```
vidmaker/
  __main__.py   command-line interface (render / auto / demo)
  recipe.py     loading + checking recipes, automatic recipe from a folder
  render.py     builds each segment and the final video with FFmpeg
  ffmpeg.py     helpers for running ffmpeg / ffprobe
  demo.py       generates sample clips
examples/recipe.json
tests/test_vidmaker.py
```

Run the tests with:

```bash
python -m unittest discover -s tests
```

## Ideas to extend it

- Subtitles from an `.srt` file (FFmpeg's `subtitles` filter)
- Automatic speech-to-text captions (e.g. with Whisper)
- Cross-dissolve transitions with FFmpeg's `xfade` filter
- A simple web or drag-and-drop interface for building recipes
