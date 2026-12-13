"""Create sample footage so you can try vidmaker without your own videos.

The clips are made on purpose with boring parts (still picture, quiet) and
exciting parts (movement, loud), so you can see the automatic editor pick the
good bits and skip the dull ones.
"""

import os

from . import ffmpeg

DUR = 10


def _clip(folder, name, size, exciting, tone, boring_secs, verbose):
    """`boring_secs` of a still picture, then moving footage until DUR."""
    lively = DUR - boring_secs
    graph = (f"color=c=#556270:s={size}:r=30:d={boring_secs}[a];"
             f"{exciting}=s={size}:r=30:d={lively}[b];[a][b]concat=n=2[v]")
    args = ["-filter_complex", graph, "-map", "[v]"]
    if tone:
        args = ["-f", "lavfi", "-i", f"sine=frequency={tone}:duration={DUR}:sample_rate=44100"] + args
        args += ["-map", "0:a", "-af", f"volume='if(gte(t,{boring_secs}),0.6,0.04)':eval=frame",
                 "-c:a", "aac"]
    args += ["-t", str(DUR), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast"]
    ffmpeg.run(args + [os.path.join(folder, name)], verbose)


def make_samples(folder, verbose=False):
    os.makedirs(folder, exist_ok=True)
    _clip(folder, "01_experiment_setup.mp4", "1280x720", "testsrc2", 440, 5, verbose)
    _clip(folder, "02_mixing_the_chemicals.mp4", "640x480", "testsrc", 660, 2, verbose)
    _clip(folder, "03_results_vertical_phone.mp4", "480x854", "testsrc", None, 4, verbose)
    _clip(folder, "04_cleaning_up.mp4", "1280x720", "testsrc2", 330, 7, verbose)
    # A still photo.
    ffmpeg.run(["-f", "lavfi", "-i",
                "life=s=320x240:mold=10:r=1:ratio=0.5:death_color=#1e3a8a:life_color=#fbbf24",
                "-frames:v", "1", os.path.join(folder, "05_class_photo.png")], verbose)
    return folder
