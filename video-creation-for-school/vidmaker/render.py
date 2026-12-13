"""Turn a recipe into a finished video.

How it works:
  0. The automatic editor (plan.py) picks the best part of each clip and the
     moments for the hook. If the music is AI-generated, its tempo is chosen
     first so every cut can land exactly on a beat.
  1. Every segment (hook, title card, clip or image) is rendered on its own
     into a temporary file with the SAME size, frame rate and audio format,
     with its text and transitions already applied.
  2. The segments are joined end-to-end (fast, no re-encoding).
  3. Music is composed (or loaded), faded out at the end, made quieter while
     people speak ("ducking"), and mixed in.
"""

import math
import os
import random
import shutil
import tempfile
import textwrap

from . import ffmpeg, music, plan
from .ffmpeg import filter_path

AUDIO_RATE = 44100
VIDEO_CODEC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
AUDIO_CODEC = ["-c:a", "aac", "-b:a", "160k", "-ar", str(AUDIO_RATE), "-ac", "2"]
SILENCE = ["-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]


def _write_text(tmp, name, text, width):
    """drawtext reads text from a file, which avoids tricky escaping rules."""
    lines = []
    for paragraph in str(text).split("\n"):
        lines.extend(textwrap.wrap(paragraph, width) or [""])
    path = os.path.join(tmp, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def _drawtext(textfile, font, size, color="white", x="(w-text_w)/2", y="(h-text_h)/2",
              box=False, alpha=None):
    opts = [
        f"textfile='{filter_path(textfile)}'",
        f"fontsize={size}",
        f"fontcolor={color}",
        f"x={x}",
        f"y={y}",
        "line_spacing=8",
    ]
    if font:
        opts.insert(0, f"fontfile='{filter_path(font)}'")
    if box is True:
        opts += ["box=1", "boxcolor=black@0.55", f"boxborderw={max(6, size // 3)}"]
    elif box:  # a colour
        opts += ["box=1", f"boxcolor={box}", f"boxborderw={max(8, size // 3)}"]
    else:
        opts += ["shadowcolor=black@0.6", "shadowx=2", "shadowy=2"]
    if alpha:
        opts.append(f"alpha='{alpha}'")
    return "drawtext=" + ":".join(opts)


def _fades(duration, fade_in, fade_out=None, kind="v"):
    fade_out = fade_in if fade_out is None else fade_out
    fade_in = min(fade_in, duration / 4)
    fade_out = min(fade_out, duration / 4)
    prefix = "" if kind == "v" else "a"
    out = []
    if fade_in > 0:
        out.append(f"{prefix}fade=t=in:st=0:d={fade_in:.3f}")
    if fade_out > 0:
        out.append(f"{prefix}fade=t=out:st={duration - fade_out:.3f}:d={fade_out:.3f}")
    return out


def _fit(w, h, fps):
    """Scale any picture to fit the frame, with black bars if needed."""
    return [
        f"scale={w}:{h}:force_original_aspect_ratio=decrease",
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black",
        "setsar=1",
        f"fps={fps}",
    ]


def _punch_zoom(w, h, dur, amount):
    """Slowly zoom in (amount=0.08 means 8% bigger by the end)."""
    return [
        f"scale=w='2*trunc({w}*(1+{amount}*t/{dur:.3f})/2)':h=-2:eval=frame",
        f"crop={w}:{h}",
        "setsar=1",
    ]


def _caption_filter(seg, recipe, tmp, idx):
    if not seg.get("caption"):
        return []
    h = recipe["height"]
    size = max(16, h // 18)
    tf = _write_text(tmp, f"caption_{idx}.txt", seg["caption"], 42)
    position = seg.get("caption_position", "bottom")
    y = f"{h // 14}" if position == "top" else f"h-text_h-{h // 12}"
    return [_drawtext(tf, recipe["font"], size, y=y, box=True)]


def _atempo_chain(speed):
    """atempo only accepts 0.5..2, so chain several for bigger changes."""
    parts = []
    while speed > 2.0:
        parts.append("atempo=2.0")
        speed /= 2.0
    while speed < 0.5:
        parts.append("atempo=0.5")
        speed /= 0.5
    parts.append(f"atempo={speed:.4f}")
    return parts


def _snap(recipe, seconds, minimum_beats=2, round_down=False):
    """Make a length a whole number of music beats (when beat-syncing)."""
    beat = recipe.get("_beat")
    if not beat:
        return seconds
    beats = seconds / beat
    beats = math.floor(beats + 1e-6) if round_down else round(beats)
    return max(minimum_beats, beats) * beat


# ------------------------------------------------------------------ segments

def render_title(seg, recipe, tmp, idx, out, verbose):
    w, h, fps = recipe["width"], recipe["height"], recipe["fps"]
    dur = _snap(recipe, float(seg["duration"]))
    vf = []
    title_size = max(24, h // 9)
    tf = _write_text(tmp, f"title_{idx}.txt", seg["text"], 28)
    if seg.get("subtitle"):
        sf = _write_text(tmp, f"subtitle_{idx}.txt", seg["subtitle"], 50)
        vf.append(_drawtext(tf, recipe["font"], title_size, seg["color"], y=f"(h/2)-text_h-{h // 40}"))
        vf.append(_drawtext(sf, recipe["font"], title_size // 2, seg["color"], y=f"(h/2)+{h // 40}"))
    else:
        vf.append(_drawtext(tf, recipe["font"], title_size, seg["color"]))
    vf += _fades(dur, recipe["transition"])
    ffmpeg.run([
        "-f", "lavfi", "-i", f"color=c={seg['background']}:s={w}x{h}:r={fps}:d={dur}",
        *SILENCE, "-vf", ",".join(vf), "-t", f"{dur}", "-shortest",
        *VIDEO_CODEC, *AUDIO_CODEC, out,
    ], verbose)
    return dur


def render_image(seg, recipe, tmp, idx, out, verbose):
    w, h, fps = recipe["width"], recipe["height"], recipe["fps"]
    dur = _snap(recipe, float(seg["duration"]))
    frames = int(round(dur * fps))
    if seg.get("zoom"):
        # Slow "Ken Burns" zoom towards the centre of the photo.
        rate = 0.15 / max(frames, 1)
        vf = [
            f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=decrease",
            f"pad={w * 2}:{h * 2}:(ow-iw)/2:(oh-ih)/2:black",
            f"zoompan=z='min(zoom+{rate:.6f},1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={w}x{h}:fps={fps}",
            "setsar=1",
        ]
        inputs = ["-i", seg["file"]]
    else:
        vf = _fit(w, h, fps)
        inputs = ["-loop", "1", "-framerate", str(fps), "-i", seg["file"]]
    vf += _caption_filter(seg, recipe, tmp, idx)
    vf += _fades(dur, recipe["transition"])
    vf.append("format=yuv420p")
    ffmpeg.run([
        *inputs, *SILENCE,
        "-vf", ",".join(vf), "-map", "0:v", "-map", "1:a",
        "-t", f"{dur}", *VIDEO_CODEC, *AUDIO_CODEC, out,
    ], verbose)
    return dur


def render_clip(seg, recipe, tmp, idx, out, verbose, overlays=None, fade_in=None,
                fade_out=None, flash=False, min_beats=2):
    w, h, fps = recipe["width"], recipe["height"], recipe["fps"]
    info = ffmpeg.probe(seg["file"])
    if not info["has_video"]:
        raise ffmpeg.FFmpegError(f"{seg['file']} has no video stream")
    start = float(seg["start"])
    end = seg.get("end")
    end = min(float(end), info["duration"]) if end is not None else info["duration"]
    if seg.get("max_length"):
        end = min(end, start + float(seg["max_length"]))
    if end <= start:
        raise ffmpeg.FFmpegError(f"{seg['file']}: start ({start}s) is past the end of the video")
    speed = float(seg["speed"])
    dur = _snap(recipe, (end - start) / speed, min_beats, round_down=True)
    end = min(info["duration"], start + dur * speed)
    dur = (end - start) / speed

    vf = _fit(w, h, fps)
    if speed != 1.0:
        vf.insert(0, f"setpts=PTS/{speed}")
    if seg.get("zoom"):
        vf += _punch_zoom(w, h, dur, 0.08 if seg["zoom"] is True else float(seg["zoom"]))
    vf += _caption_filter(seg, recipe, tmp, idx)
    vf += overlays or []
    fi = recipe["transition"] if fade_in is None else fade_in
    fo = recipe["transition"] if fade_out is None else fade_out
    if flash:
        # A quick white flash on the cut: a classic "hook" edit.
        vf.append("fade=t=in:st=0:d=0.12:color=white")
        fi = 0
    vf += _fades(dur, fi, fo)

    args = ["-ss", f"{start}", "-to", f"{end}", "-i", seg["file"]]
    if info["has_audio"] and float(seg["volume"]) > 0:
        af = [f"aresample={AUDIO_RATE}", "aformat=channel_layouts=stereo"]
        if speed != 1.0:
            af += _atempo_chain(speed)
        af.append(f"volume={float(seg['volume'])}")
        # Always a tiny audio fade so hard cuts don't click.
        af += _fades(dur, max(fi, 0.02), max(fo, 0.02), "a")
        args += ["-filter_complex", f"[0:v]{','.join(vf)}[v];[0:a]{','.join(af)}[a]",
                 "-map", "[v]", "-map", "[a]"]
    else:
        # Muted or silent clip: add a silent track so every segment matches.
        args += SILENCE + ["-filter_complex", f"[0:v]{','.join(vf)}[v]", "-map", "[v]", "-map", "1:a"]
    args += ["-t", f"{dur}", *VIDEO_CODEC, *AUDIO_CODEC, out]
    ffmpeg.run(args, verbose)
    return dur


def render_hook(seg, recipe, tmp, idx, out, verbose):
    """Fast montage of the best moments with big text on top."""
    h = recipe["height"]
    shots = seg["shots"]
    if not shots:
        raise ffmpeg.FFmpegError("The hook has no shots")
    overlays = []
    if seg.get("text"):
        tf = _write_text(tmp, f"hook_{idx}.txt", seg["text"], 22)
        overlays = [_drawtext(tf, recipe["font"], max(28, h // 10), "white", y=f"h*0.12",
                              box=seg.get("text_background", "#dc2626@0.9"))]
    parts, total = [], 0.0
    for n, shot in enumerate(shots):
        shot = {"speed": 1.0, "volume": float(seg.get("volume", 0.7)), "zoom": 0.12, **shot}
        part = os.path.join(tmp, f"hook_{idx}_{n}.mp4")
        last = n == len(shots) - 1
        total += render_clip(shot, recipe, tmp, f"{idx}_{n}", part, verbose, overlays=overlays,
                             fade_in=0, fade_out=0.25 if last else 0, flash=n > 0, min_beats=2)
        parts.append(part)
    _concat(parts, out, tmp, f"hook_{idx}", verbose)
    return total


RENDERERS = {"title": render_title, "image": render_image, "clip": render_clip, "hook": render_hook}


def _describe(seg):
    if seg["type"] == "title":
        return f'title card "{seg["text"]}"'
    if seg["type"] == "hook":
        return f"hook: {len(seg['shots'])} best moments" + (f' + "{seg["text"]}"' if seg["text"] else "")
    return f'{seg["type"]} {os.path.basename(seg["file"])}'


# ------------------------------------------------------------- joining/music

def _concat(parts, out, tmp, name, verbose):
    listfile = os.path.join(tmp, f"{name}_list.txt")
    with open(listfile, "w", encoding="utf-8") as f:
        for p in parts:
            f.write(f"file '{p}'\n")
    ffmpeg.run(["-f", "concat", "-safe", "0", "-i", listfile, "-c", "copy",
                "-movflags", "+faststart", out], verbose)


def _add_music(video, total, music_cfg, music_file, out, verbose):
    vol = float(music_cfg["volume"])
    fade = min(float(music_cfg["fade_out"]), total / 2)
    music_chain = (
        f"[1:a]aresample={AUDIO_RATE},aformat=channel_layouts=stereo,"
        f"volume={vol},atrim=0:{total:.3f},"
        f"afade=t=out:st={max(total - fade, 0):.3f}:d={fade:.3f}[m]"
    )
    if music_cfg.get("duck", True):
        # Turn the music down automatically whenever the clips have sound.
        mix = (
            f"{music_chain};[0:a]asplit=2[voice][key];"
            "[m][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked];"
            "[voice][ducked]amix=inputs=2:duration=first:normalize=0[a]"
        )
    else:
        mix = f"{music_chain};[0:a][m]amix=inputs=2:duration=first:normalize=0[a]"
    ffmpeg.run([
        "-i", video, "-stream_loop", "-1", "-i", music_file,
        "-filter_complex", mix, "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", *AUDIO_CODEC, "-t", f"{total:.3f}", "-movflags", "+faststart", out,
    ], verbose)


def render(recipe, verbose=False, keep_temp=False, log=print):
    """Render a (normalized) recipe. Returns the output path."""
    ffmpeg.require_tools()
    recipe = dict(recipe)
    if recipe["font"] is None:
        recipe["font"] = ffmpeg.default_font()
    plan.resolve(recipe, log)

    music_cfg = recipe["music"]
    if music_cfg and music_cfg.get("generate"):
        music_cfg = dict(music_cfg)
        if music_cfg.get("seed") is None:
            music_cfg["seed"] = random.randrange(10_000)
        bpm = music.compose(1, music_cfg["mood"], music_cfg["seed"])[0]
        if music_cfg.get("beat_sync", True):
            recipe["_beat"] = 60.0 / bpm
            log(f"AI music: {music_cfg['mood']}, {bpm} BPM - cutting on the beat")

    tmp = tempfile.mkdtemp(prefix="vidmaker_")
    try:
        parts, total, hook_seconds = [], 0.0, 0.0
        n = len(recipe["segments"])
        for i, seg in enumerate(recipe["segments"], start=1):
            log(f"[{i}/{n}] {_describe(seg)}")
            out = os.path.join(tmp, f"seg_{i:03d}.mp4")
            dur = RENDERERS[seg["type"]](seg, recipe, tmp, i, out, verbose)
            if i == 1 and seg["type"] == "hook":
                hook_seconds = dur
            total += dur
            parts.append(out)

        log(f"Joining {n} segments ({total:.1f}s)...")
        joined = os.path.join(tmp, "joined.mp4")
        _concat(parts, joined, tmp, "all", verbose)

        output = recipe["output"]
        os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
        if music_cfg:
            if music_cfg.get("generate"):
                music_file = os.path.join(tmp, "ai_music.m4a")
                music.generate(music_file, total + 1, music_cfg["mood"], music_cfg["seed"],
                               hook_seconds, log)
            else:
                music_file = music_cfg["file"]
                log(f"Adding music: {os.path.basename(music_file)}")
            _add_music(joined, total, music_cfg, music_file, output, verbose)
        else:
            shutil.move(joined, output)
        log(f"Done! Saved {output}")
        return output
    finally:
        if keep_temp:
            log(f"Temporary files kept in {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)
