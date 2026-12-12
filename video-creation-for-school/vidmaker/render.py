"""Turn a recipe into a finished video.

How it works:
  1. Every segment (title card, clip or image) is rendered on its own into a
     temporary file with the SAME size, frame rate and audio format, with its
     caption and a fade in/out already applied.
  2. The segments are joined end-to-end (fast, no re-encoding).
  3. If there is background music, it is looped, faded out at the end, made
     quieter while people speak ("ducking"), and mixed in.
"""

import os
import shutil
import tempfile
import textwrap

from . import ffmpeg
from .ffmpeg import filter_path

AUDIO_RATE = 44100
VIDEO_CODEC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
AUDIO_CODEC = ["-c:a", "aac", "-b:a", "160k", "-ar", str(AUDIO_RATE), "-ac", "2"]


def _write_text(tmp, name, text, width):
    """drawtext reads text from a file, which avoids tricky escaping rules."""
    lines = []
    for paragraph in str(text).split("\n"):
        lines.extend(textwrap.wrap(paragraph, width) or [""])
    path = os.path.join(tmp, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def _drawtext(textfile, font, size, color="white", x="(w-text_w)/2", y="(h-text_h)/2", box=False):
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
    if box:
        opts += ["box=1", "boxcolor=black@0.55", f"boxborderw={max(6, size // 3)}"]
    else:
        opts += ["shadowcolor=black@0.6", "shadowx=2", "shadowy=2"]
    return "drawtext=" + ":".join(opts)


def _fades(duration, fade, kind="v"):
    if fade <= 0 or duration <= 2 * fade:
        fade = min(fade, duration / 4)
    if fade <= 0:
        return []
    prefix = "" if kind == "v" else "a"
    return [
        f"{prefix}fade=t=in:st=0:d={fade:.3f}",
        f"{prefix}fade=t=out:st={duration - fade:.3f}:d={fade:.3f}",
    ]


def _fit(w, h, fps):
    """Scale any picture to fit the frame, with black bars if needed."""
    return [
        f"scale={w}:{h}:force_original_aspect_ratio=decrease",
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black",
        "setsar=1",
        f"fps={fps}",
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


def render_title(seg, recipe, tmp, idx, out, verbose):
    w, h, fps = recipe["width"], recipe["height"], recipe["fps"]
    dur = float(seg["duration"])
    vf = []
    title_size = max(24, h // 9)
    if seg.get("subtitle"):
        tf = _write_text(tmp, f"title_{idx}.txt", seg["text"], 28)
        sf = _write_text(tmp, f"subtitle_{idx}.txt", seg["subtitle"], 50)
        vf.append(_drawtext(tf, recipe["font"], title_size, seg["color"], y=f"(h/2)-text_h-{h // 40}"))
        vf.append(_drawtext(sf, recipe["font"], title_size // 2, seg["color"], y=f"(h/2)+{h // 40}"))
    else:
        tf = _write_text(tmp, f"title_{idx}.txt", seg["text"], 28)
        vf.append(_drawtext(tf, recipe["font"], title_size, seg["color"]))
    vf += _fades(dur, recipe["transition"])
    ffmpeg.run([
        "-f", "lavfi", "-i", f"color=c={seg['background']}:s={w}x{h}:r={fps}:d={dur}",
        "-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo",
        "-vf", ",".join(vf), "-t", f"{dur}", "-shortest",
        *VIDEO_CODEC, *AUDIO_CODEC, out,
    ], verbose)
    return dur


def render_image(seg, recipe, tmp, idx, out, verbose):
    w, h, fps = recipe["width"], recipe["height"], recipe["fps"]
    dur = float(seg["duration"])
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
        *inputs,
        "-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo",
        "-vf", ",".join(vf), "-map", "0:v", "-map", "1:a",
        "-t", f"{dur}", *VIDEO_CODEC, *AUDIO_CODEC, out,
    ], verbose)
    return dur


def render_clip(seg, recipe, tmp, idx, out, verbose):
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
    dur = (end - start) / speed

    vf = _fit(w, h, fps)
    if speed != 1.0:
        vf.insert(0, f"setpts=PTS/{speed}")
    vf += _caption_filter(seg, recipe, tmp, idx)
    vf += _fades(dur, recipe["transition"])

    args = ["-ss", f"{start}", "-to", f"{end}", "-i", seg["file"]]
    if info["has_audio"] and float(seg["volume"]) > 0:
        af = [f"aresample={AUDIO_RATE}", "aformat=channel_layouts=stereo"]
        if speed != 1.0:
            af += _atempo_chain(speed)
        af.append(f"volume={float(seg['volume'])}")
        af += _fades(dur, recipe["transition"], "a")
        filters = f"[0:v]{','.join(vf)}[v];[0:a]{','.join(af)}[a]"
        args += ["-filter_complex", filters, "-map", "[v]", "-map", "[a]"]
    else:
        # Muted or silent clip: add a silent track so every segment matches.
        args += ["-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
        args += ["-filter_complex", f"[0:v]{','.join(vf)}[v]", "-map", "[v]", "-map", "1:a"]
    args += ["-t", f"{dur}", *VIDEO_CODEC, *AUDIO_CODEC, out]
    ffmpeg.run(args, verbose)
    return dur


RENDERERS = {"title": render_title, "image": render_image, "clip": render_clip}


def _describe(seg):
    if seg["type"] == "title":
        return f'title card "{seg["text"]}"'
    return f'{seg["type"]} {os.path.basename(seg["file"])}'


def _add_music(video, total, music, out, verbose):
    vol = float(music["volume"])
    fade = min(float(music["fade_out"]), total / 2)
    music_chain = (
        f"[1:a]aresample={AUDIO_RATE},aformat=channel_layouts=stereo,"
        f"volume={vol},atrim=0:{total:.3f},"
        f"afade=t=out:st={max(total - fade, 0):.3f}:d={fade:.3f}[m]"
    )
    if music.get("duck", True):
        # Turn the music down automatically whenever the clips have sound.
        mix = (
            f"{music_chain};[0:a]asplit=2[voice][key];"
            "[m][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked];"
            "[voice][ducked]amix=inputs=2:duration=first:normalize=0[a]"
        )
    else:
        mix = f"{music_chain};[0:a][m]amix=inputs=2:duration=first:normalize=0[a]"
    ffmpeg.run([
        "-i", video, "-stream_loop", "-1", "-i", music["file"],
        "-filter_complex", mix, "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", *AUDIO_CODEC, "-t", f"{total:.3f}", "-movflags", "+faststart", out,
    ], verbose)


def render(recipe, verbose=False, keep_temp=False, log=print):
    """Render a (normalized) recipe. Returns the output path."""
    ffmpeg.require_tools()
    if recipe["font"] is None:
        recipe = {**recipe, "font": ffmpeg.default_font()}

    tmp = tempfile.mkdtemp(prefix="vidmaker_")
    try:
        parts, total = [], 0.0
        n = len(recipe["segments"])
        for i, seg in enumerate(recipe["segments"], start=1):
            log(f"[{i}/{n}] {_describe(seg)}")
            out = os.path.join(tmp, f"seg_{i:03d}.mp4")
            total += RENDERERS[seg["type"]](seg, recipe, tmp, i, out, verbose)
            parts.append(out)

        log(f"Joining {n} segments ({total:.1f}s)...")
        listfile = os.path.join(tmp, "list.txt")
        with open(listfile, "w", encoding="utf-8") as f:
            for p in parts:
                f.write(f"file '{p}'\n")
        joined = os.path.join(tmp, "joined.mp4")
        ffmpeg.run(["-f", "concat", "-safe", "0", "-i", listfile, "-c", "copy",
                    "-movflags", "+faststart", joined], verbose)

        output = recipe["output"]
        os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
        if recipe["music"]:
            log(f"Adding music: {os.path.basename(recipe['music']['file'])}")
            _add_music(joined, total, recipe["music"], output, verbose)
        else:
            shutil.move(joined, output)
        log(f"Done! Saved {output}")
        return output
    finally:
        if keep_temp:
            log(f"Temporary files kept in {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)
