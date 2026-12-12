"""Create some sample footage so you can try vidmaker without your own videos."""

import os

from . import ffmpeg


def make_samples(folder, verbose=False):
    os.makedirs(folder, exist_ok=True)
    samples = [
        # (file name, video test pattern, tone frequency or None for silence)
        ("01_experiment_setup.mp4", "testsrc2=s=1280x720:r=30", 440),
        ("02_mixing_the_chemicals.mp4", "smptebars=s=640x480:r=25", 660),
        ("03_results_vertical_phone.mp4", "testsrc=s=480x854:r=30", None),
    ]
    for name, src, tone in samples:
        out = os.path.join(folder, name)
        args = ["-f", "lavfi", "-i", f"{src}:d=6"]
        if tone:
            args += ["-f", "lavfi", "-i", f"sine=frequency={tone}:duration=6:sample_rate=44100",
                     "-af", "volume=0.3"]
        args += ["-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast"]
        if tone:
            args += ["-c:a", "aac"]
        ffmpeg.run(args + [out], verbose)

    ffmpeg.run(["-f", "lavfi", "-i", "life=s=320x240:mold=10:r=1:ratio=0.5:death_color=#1e3a8a:life_color=#fbbf24",
                "-frames:v", "1", os.path.join(folder, "04_class_photo.png")], verbose)
    # A gentle two-note "music" loop.
    ffmpeg.run(["-f", "lavfi", "-i", "sine=frequency=262:duration=4",
                "-f", "lavfi", "-i", "sine=frequency=330:duration=4",
                "-filter_complex", "amix=inputs=2,volume=0.5,aloop=loop=-1:size=176400,atrim=0:8",
                os.path.join(folder, "music.m4a")], verbose)
    return folder
