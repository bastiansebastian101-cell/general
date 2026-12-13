# Video Creation for School 🎬

An **automated video editor** for school projects. Put your clips and photos in a
folder, run one command, and get a finished, edited video:

- **🪝 A hook.** The video opens with a fast montage of the most exciting moments
  from your clips: hard cuts on the beat, white flash transitions, a punch-in zoom
  and big text like *"Will it explode?!"*. It makes people keep watching.
- **✂️ Only the good parts.** Every clip is analysed for **movement** and **sound**.
  The best stretch of each clip is kept and the boring parts (still camera, silence,
  dark frames) are cut. With `--best N` only the N most interesting clips are used.
- **🎵 Generated music.** An original soundtrack is composed for every video, in
  the mood you choose. It has an energetic start under the hook, a quiet breakdown
  under the title, a build-up, a full "drop" and a proper ending. Its tempo sets
  the edit, so **every cut lands on the beat**.
- A title card, captions, smooth fades, photos as slides with a slow zoom, phone
  videos letterboxed, and music that gets quieter automatically when someone is
  talking ("ducking").

It is written in plain Python (no extra packages, no internet, no API keys) and uses
[FFmpeg](https://ffmpeg.org) to do the video work.

## Setup

1. Install **Python 3.8+**.
2. Install **FFmpeg** and check that `ffmpeg -version` works in a terminal:
   - Windows: `winget install ffmpeg`
   - macOS: `brew install ffmpeg`
   - Linux: `sudo apt install ffmpeg`
3. Open a terminal in this `video-creation-for-school` folder.

## Try it in 15 seconds

```bash
python -m vidmaker demo
```

This creates sample clips in `demo_project/`. Each clip has a boring part and an
exciting part. The tool then edits them into `demo_project/final_video.mp4`, and you
can watch it pick the good bits:

```
Ranking 4 clips to keep the best 3...
  leaving out 03_results_vertical_phone.mp4 (less going on)
Finding the best moments in your clips...
  best part of 01_experiment_setup.mp4: 5.0s - 9.0s
  hook shot: 02_mixing_the_chemicals.mp4 2.0s - 3.0s
  ...
AI music: upbeat, 118 BPM - cutting on the beat
```

## Make a video from your own clips

1. Put your videos (`.mp4 .mov .mkv .avi .webm`) and photos (`.jpg .png ...`) in one folder.
   They play **in alphabetical order**, so name them `01_intro.mp4`, `02_experiment.mp4`, ...
2. Run:

```bash
python -m vidmaker auto my_clips --hook "Can plants grow in the dark?" --title "How Plants Grow" --subtitle "Class 7B" --mood inspiring -o plants.mp4
```

Captions come from the file names, so `02_watering_the_seeds.mp4` becomes "Watering the seeds".

| Option | What it does |
| --- | --- |
| `--hook "TEXT"` | big text over the opening montage of best moments |
| `--no-hook` | start straight with the title instead |
| `--best 5` | keep only the 5 most interesting clips (they stay in order) |
| `--max-clip 6` | seconds to use from each clip. The **most interesting** 6 s are picked (`0` = whole clip) |
| `--no-smart` | use the start of each clip instead of its best part |
| `--mood chill` | style of the generated music: `upbeat`, `chill`, `epic`, `inspiring`, `mysterious` |
| `--music song.mp3` | use your own music file instead (also used automatically if the folder has an audio file) |
| `--image-seconds 4` | how long each photo is shown |
| `--outro "Thanks!"` | text of the closing card (`""` for none) |
| `--no-captions` | don't add captions |
| `--dry-run` | only plan the edit and write `recipe.json`, don't make the video |

### Change what the auto-editor picked

Automatic mode saves every decision in **`recipe.json`** in your folder: which part of
each clip was used, which moments are in the hook, and which song (`seed`) was made.
Change anything you like and render again:

```bash
python -m vidmaker render my_clips/recipe.json
```

Don't like the song? Change `"seed"` to any other number for a completely new one,
or change `"mood"`.

### Just the music

```bash
python -m vidmaker music my_song.m4a --seconds 60 --mood epic --seed 7
```

## Recipes: full control

A recipe is a JSON file describing the video from start to finish. File paths are
relative to the recipe file. See [`examples/recipe.json`](examples/recipe.json).
Run `python -m vidmaker demo examples/clips` first to create its sample clips.

```json
{
  "output": "my_project_video.mp4",
  "width": 1280, "height": 720, "fps": 30,
  "transition": 0.4,
  "music": { "generate": true, "mood": "upbeat", "seed": 42, "volume": 0.3 },
  "segments": [
    { "type": "hook", "text": "Will it explode?!" },
    { "type": "title", "text": "How Plants Grow", "subtitle": "Class 7B", "duration": 3 },
    { "type": "clip", "file": "day1.mp4", "highlight": true, "max_length": 4, "caption": "Day 1" },
    { "type": "clip", "file": "week1.mp4", "start": 2, "end": 8, "speed": 2, "zoom": true },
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
| `music` | none | see below |

**Music:** `"ai"` for generated music, a file name, or an object:
`{"generate": true, "mood": "upbeat", "seed": 42}` for generated music, or `{"file": "song.mp3"}`.
Both kinds also take `volume` (0.3), `fade_out` (2 s) and `duck` (true: quieter while people talk).
Generated music also takes `beat_sync` (true: snap every segment length to whole beats).

### Segment types

**`hook`**: fast opening montage of the best moments.
`text`, `count` (4 shots), `shot_length` (1.0 s), `volume` (0.7, the clips' own sound),
`text_background` (`#dc2626@0.9`). Leave out `shots` to let the editor choose, or list them
yourself: `"shots": [{"file": "a.mp4", "start": 3.5, "end": 4.5}, ...]`

**`title`**: coloured card with big text.
`text`, `subtitle`, `duration` (3), `background` (`#1e3a8a`, any colour name or hex), `color` (`white`)

**`clip`**: part of a video.
`file`, `start` (0), `end` (end of video), `highlight` (true: let the editor find the best
`max_length` seconds), `max_length`, `speed` (0.25–4), `volume` (1.0; `0` = mute),
`zoom` (true or an amount like `0.1`: slow punch-in), `caption`, `caption_position` (`bottom`/`top`)

**`image`**: a photo.
`file`, `duration` (4), `zoom` (true), `caption`, `caption_position`

## How it works

| Step | File | What happens |
| --- | --- | --- |
| 1. Analyse | `highlights.py` | Each clip is scanned in 0.25 s steps. **Motion** is the average pixel change between frames (FFmpeg `signalstats` YDIF). **Sound** is the loudness (RMS) compared with the rest of the clip. Dark frames score 0. A sliding window finds the best stretch, and peak search finds the best short moments. |
| 2. Plan | `plan.py` | Picks each clip's best part, ranks clips for `--best`, and chooses hook shots from different clips. The biggest moment goes last, so the hook ends on its peak. |
| 3. Compose | `music.py` | Picks a key, tempo and chord progression for the mood. It writes a bass line, chords, a melody (a short motif repeated with variations) and drums, in sections that fit the video. Then it synthesizes the instruments from sine waves and noise and adds echo, a limiter and loudness levelling. |
| 4. Render | `render.py` | Renders each segment at the same size, frame rate and audio format, with lengths snapped to whole beats. Then it joins them and mixes in the music with ducking. |

The music is made by a rule-based **generative composer**: music theory rules plus
controlled randomness. It is not a neural network trained on other people's songs.
That means it runs offline in seconds, and every track is original and free to use in
your project.

Add `-v` before the command (`python -m vidmaker -v auto ...`) to see every FFmpeg
command that is run. It's a good way to learn how FFmpeg works.

## Project layout

```
vidmaker/
  __main__.py    command line (auto / render / music / demo)
  recipe.py      loading + checking recipes, automatic recipe from a folder
  highlights.py  scoring clips for motion and sound
  plan.py        the auto-editor: best parts, clip ranking, hook shots
  music.py       generative music composer + synthesizer
  render.py      builds each segment and the final video with FFmpeg
  ffmpeg.py      helpers for running ffmpeg / ffprobe
  demo.py        generates sample clips
examples/recipe.json
tests/test_vidmaker.py
```

Run the tests with:

```bash
python -m unittest discover -s tests
```

## Ideas to extend it

- Automatic speech-to-text captions (e.g. with Whisper)
- Detect faces or smiles to score moments even better
- Use a neural music model (or a music API) as another `music` option
- Cross-dissolve transitions with FFmpeg's `xfade` filter
- A simple web or drag-and-drop interface for building recipes
