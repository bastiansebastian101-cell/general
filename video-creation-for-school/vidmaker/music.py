"""Generative background music: composes and synthesizes an original track.

No internet, API key or extra packages are needed. The composer picks a key,
tempo and chord progression for the chosen mood, then writes a bass line,
chords, a melody and drums bar by bar using rules from music theory plus
controlled randomness (the "seed"). The same seed always gives the same song,
a different seed gives a new one.

The track is shaped to fit the video: a quiet intro, a build-up, a full
"drop" section with drums, and an ending that resolves on the home chord.
Its tempo (BPM) is returned so the video cuts can land on the beat.
"""

import array
import math
import os
import random
import tempfile
import wave

from . import ffmpeg

RATE = 44100

# Each mood: tempo range, scale, chord progressions (scale degrees, 0 = home
# chord), instrument sounds and how busy the drums are.
MOODS = {
    "upbeat": {"bpm": (112, 128), "minor": False, "progressions": [[0, 4, 5, 3], [0, 5, 3, 4], [3, 4, 0, 5]],
               "lead": "pluck", "pad": "saw", "hats": 8, "density": 0.8},
    "chill": {"bpm": (80, 92), "minor": False, "progressions": [[1, 4, 0, 5], [3, 2, 1, 0], [0, 5, 1, 4]],
              "lead": "bell", "pad": "soft", "hats": 8, "density": 0.45},
    "epic": {"bpm": (88, 100), "minor": True, "progressions": [[0, 5, 2, 6], [0, 3, 5, 4], [5, 6, 0, 0]],
             "lead": "saw", "pad": "saw", "hats": 4, "density": 0.55},
    "inspiring": {"bpm": (100, 112), "minor": False, "progressions": [[5, 3, 0, 4], [0, 4, 5, 3], [3, 0, 4, 5]],
                  "lead": "bell", "pad": "soft", "hats": 8, "density": 0.6},
    "mysterious": {"bpm": (84, 96), "minor": True, "progressions": [[0, 5, 0, 4], [0, 1, 0, 6], [0, 3, 6, 4]],
                   "lead": "bell", "pad": "soft", "hats": 4, "density": 0.35},
}

MAJOR = [0, 2, 4, 5, 7, 9, 11]
MINOR = [0, 2, 3, 5, 7, 8, 10]


def _freq(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


# ---------------------------------------------------------------- instruments

def _envelope(n, attack, release_shape):
    a = max(1, int(attack * RATE))
    return [min(1.0, i / a) * math.exp(-release_shape * i / RATE) for i in range(n)]


def _tone(freq, seconds, kind, vol):
    n = int(seconds * RATE)
    if kind == "pluck":
        env, harmonics = _envelope(n, 0.004, 6.0), [(1, 1.0), (2, 0.5), (3, 0.25), (4, 0.12)]
    elif kind == "bell":
        env, harmonics = _envelope(n, 0.003, 3.5), [(1, 1.0), (2.0, 0.35), (3.01, 0.2), (4.2, 0.1)]
    elif kind == "saw":
        env, harmonics = _envelope(n, 0.03, 1.2), [(h, 1.0 / h) for h in range(1, 8)]
    elif kind == "bass":
        env, harmonics = _envelope(n, 0.005, 2.5), [(1, 1.0), (2, 0.3)]
    else:  # soft pad
        env, harmonics = _envelope(n, 0.25, 0.4), [(1, 1.0), (2, 0.15)]
    # Release the last 30 ms smoothly so notes never click.
    tail = min(n, int(0.03 * RATE))
    for i in range(tail):
        env[n - 1 - i] *= i / tail
    w = [2 * math.pi * freq * h / RATE for h, _ in harmonics]
    amps = [a * vol for _, a in harmonics]
    out = [0.0] * n
    for i in range(n):
        s = 0.0
        for k in range(len(w)):
            s += amps[k] * math.sin(w[k] * i)
        out[i] = s * env[i]
    return out


def _kick():
    n = int(0.35 * RATE)
    out, phase = [], 0.0
    for i in range(n):
        t = i / RATE
        phase += 2 * math.pi * (45 + 110 * math.exp(-t * 30)) / RATE
        out.append(0.9 * math.sin(phase) * math.exp(-t * 9))
    return out


def _snare(rng):
    n = int(0.22 * RATE)
    return [(0.45 * rng.uniform(-1, 1) + 0.25 * math.sin(2 * math.pi * 190 * i / RATE))
            * math.exp(-i / RATE * 18) for i in range(n)]


def _hat(rng):
    n = int(0.06 * RATE)
    prev, out = 0.0, []
    for i in range(n):
        x = rng.uniform(-1, 1)
        out.append((x - prev) * 0.18 * math.exp(-i / RATE * 60))  # crude high-pass
        prev = x
    return out


class _Cache:
    def __init__(self):
        self.notes = {}

    def tone(self, midi, seconds, kind, vol):
        key = (midi, round(seconds, 3), kind, vol)
        if key not in self.notes:
            self.notes[key] = _tone(_freq(midi), seconds, kind, vol)
        return self.notes[key]


def _add(buf, sound, start, gain=1.0):
    start = int(start)
    end = min(len(buf), start + len(sound))
    for i in range(start, end):
        buf[i] += sound[i - start] * gain


# ------------------------------------------------------------------ composer

def compose(duration, mood="upbeat", seed=None, hook_seconds=0):
    """Plan the song. Returns (bpm, bars, style); each bar is a dict of notes.

    hook_seconds: start with a full-energy section this long (for a video
    hook), then drop to a quiet breakdown and build up again.
    """
    if mood not in MOODS:
        raise ValueError(f"Unknown mood {mood!r}. Choose from: {', '.join(MOODS)}")
    style = MOODS[mood]
    rng = random.Random(seed)
    bpm = rng.randint(*style["bpm"])
    beat = 60.0 / bpm
    bar_len = 4 * beat
    root = rng.choice([45, 46, 47, 48, 49, 50, 52]) + (0 if style["minor"] else 3)
    scale = MINOR if style["minor"] else MAJOR
    progression = rng.choice(style["progressions"])

    def degree(d, octave=0):
        return root + scale[d % 7] + 12 * (d // 7 + octave)

    n_bars = max(2, math.ceil(duration / bar_len))
    # A melody "motif" of 8 eighth-note steps, reused with variations so the
    # tune sounds like a real hook instead of random notes.
    motif = [rng.choice([0, 2, 4, 2, 4, 5, 7, None]) for _ in range(8)]
    bars = []
    hook_bars = math.ceil(hook_seconds / bar_len - 1e-6) if hook_seconds else 0
    intro_end = hook_bars + (1 if hook_bars else 2)
    for b in range(n_bars):
        pos = (b - intro_end) / max(1, n_bars - 1 - intro_end)
        if b == n_bars - 1:
            section = "end"
        elif b < hook_bars:
            section = "drop"
        elif b < intro_end:
            section = "intro"
        elif pos < 0.3:
            section = "build"
        else:
            section = "drop"
        chord_deg = 0 if section == "end" else progression[b % len(progression)]
        chord = [degree(chord_deg + k) for k in (0, 2, 4)]
        bar = {"section": section, "chord": chord, "bass": degree(chord_deg, -1), "melody": [], "drums": []}

        if section in ("build", "drop"):
            variation = rng.random() < 0.35
            for step, m in enumerate(motif):
                if m is None or rng.random() > style["density"] + 0.25:
                    continue
                if variation:
                    m += rng.choice([-1, 1, 2])
                bar["melody"].append((step * beat / 2, degree(chord_deg + m, 2), beat / 2 * rng.choice([1, 1, 2])))
        if section == "drop":
            hats = style["hats"]
            for k in range(hats):
                bar["drums"].append(("hat", k * bar_len / hats))
            bar["drums"] += [("kick", 0), ("kick", 2 * beat), ("snare", beat), ("snare", 3 * beat)]
            if style["density"] > 0.5:
                bar["drums"].append(("kick", 2.5 * beat))
        elif section == "build":
            bar["drums"] += [("kick", 0), ("kick", 2 * beat)]
            if pos + 1 / max(1, n_bars - 1 - intro_end) >= 0.3:  # snare roll into the drop
                bar["drums"] += [("snare", 2 * beat + k * beat / 4) for k in range(8)]
        elif section == "end":
            bar["drums"].append(("kick", 0))
        bars.append(bar)
    return bpm, bars, style


def synthesize(bpm, bars, style, seed=None):
    rng = random.Random(seed)
    beat = 60.0 / bpm
    bar_len = 4 * beat
    total = int(len(bars) * bar_len * RATE) + RATE
    buf = [0.0] * total
    cache = _Cache()
    drums = {"kick": _kick(), "snare": _snare(rng), "hat": _hat(rng)}

    for b, bar in enumerate(bars):
        t0 = b * bar_len * RATE
        pad_vol = 0.06 if bar["section"] != "drop" else 0.05
        hold = bar_len * (2 if bar["section"] == "end" else 1)
        for note in bar["chord"]:
            _add(buf, cache.tone(note, hold, style["pad"], pad_vol), t0)
        if bar["section"] != "intro":
            steps = (0, 2) if bar["section"] == "build" else (0, 1.5, 2, 3)
            for s in steps:
                _add(buf, cache.tone(bar["bass"], beat * 0.9, "bass", 0.22), t0 + s * beat * RATE)
        for start, note, length in bar["melody"]:
            _add(buf, cache.tone(note, length, style["lead"], 0.11), t0 + start * RATE)
        for name, start in bar["drums"]:
            _add(buf, drums[name], t0 + start * RATE)

    peak = max(1e-9, max(abs(x) for x in buf))
    return [x / peak * 0.8 for x in buf]


def generate(path, duration, mood="upbeat", seed=None, hook_seconds=0, log=print):
    """Compose a track at least `duration` seconds long. Returns its BPM."""
    if seed is None:
        seed = random.randrange(10_000)
    log(f"Composing {mood} music (seed {seed}) for {duration:.1f}s...")
    bpm, bars, style = compose(duration, mood, seed, hook_seconds)
    samples = synthesize(bpm, bars, style, seed)
    raw = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
    try:
        data = array.array("h", (int(max(-1.0, min(1.0, s)) * 32767) for s in samples))
        with wave.open(raw, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(data.tobytes())
        # Studio polish: a little echo/room and a limiter.
        ffmpeg.run(["-i", raw, "-af",
                    "aecho=0.8:0.5:60|120:0.25|0.15,"
                    "aformat=channel_layouts=stereo,"
                    "alimiter=limit=0.9,loudnorm=I=-16:TP=-1.5",
                    "-ar", str(RATE), path])
    finally:
        os.remove(raw)
    log(f"  {bpm} BPM, {len(bars)} bars -> {os.path.basename(path)}")
    return {"bpm": bpm, "seed": seed, "mood": mood}
