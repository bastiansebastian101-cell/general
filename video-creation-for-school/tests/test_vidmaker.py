import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vidmaker import RecipeError, auto_recipe, normalize, render  # noqa: E402
from vidmaker import ffmpeg  # noqa: E402
from vidmaker import highlights, music, plan  # noqa: E402
from vidmaker.demo import make_samples  # noqa: E402
from vidmaker.recipe import pretty_name  # noqa: E402

HAVE_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for name in ("b_clip.mp4", "a_photo.jpg", "song.mp3", "notes.txt"):
            open(os.path.join(self.dir, name), "w").close()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_pretty_name(self):
        self.assertEqual(pretty_name("01_my_science-project.mp4"), "My science project")
        self.assertEqual(pretty_name("2024.mp4"), "2024")

    def test_auto_recipe_orders_files_and_finds_music(self):
        r = auto_recipe(self.dir, title="Hi", max_clip=5, hook_text="Wow")
        kinds = [s["type"] for s in r["segments"]]
        self.assertEqual(kinds, ["hook", "title", "image", "clip", "title"])
        self.assertEqual(r["segments"][0]["text"], "Wow")
        self.assertEqual(r["segments"][3]["max_length"], 5)
        self.assertTrue(r["segments"][3]["highlight"])
        self.assertEqual(r["music"]["file"], "song.mp3")

    def test_auto_recipe_uses_ai_music_when_folder_has_none(self):
        os.remove(os.path.join(self.dir, "song.mp3"))
        r = auto_recipe(self.dir, hook=False, mood="chill")
        self.assertEqual(r["music"], {"generate": True, "mood": "chill", "volume": 0.3})
        self.assertNotIn("hook", [s["type"] for s in r["segments"]])
        self.assertTrue(normalize(r, self.dir)["music"]["beat_sync"])

    def test_auto_recipe_skips_previous_output(self):
        r = auto_recipe(self.dir, output="b_clip.mp4", outro="")
        self.assertEqual([s["type"] for s in r["segments"]], ["image"])

    def test_normalize_resolves_paths_and_defaults(self):
        r = normalize({"segments": [{"type": "clip", "file": "b_clip.mp4"}], "width": 641}, self.dir)
        self.assertEqual(r["width"], 640)
        self.assertEqual(r["segments"][0]["file"], os.path.join(self.dir, "b_clip.mp4"))
        self.assertEqual(r["segments"][0]["speed"], 1.0)

    def test_normalize_errors(self):
        bad = [
            {"segments": []},
            {"segments": [{"type": "video", "file": "b_clip.mp4"}]},
            {"segments": [{"type": "clip", "file": "missing.mp4"}]},
            {"segments": [{"type": "clip", "file": "b_clip.mp4", "start": 5, "end": 2}]},
            {"segments": [{"type": "clip", "file": "b_clip.mp4", "speed": 10}]},
            {"segments": [{"type": "title", "duration": 0}]},
            {"segments": [{"type": "hook", "shots": [{"file": "missing.mp4"}]}]},
            {"music": {"generate": True, "mood": "polka"}, "segments": [{"type": "title"}]},
            {"music": {"volume": 1}, "segments": [{"type": "title"}]},
        ]
        for data in bad:
            with self.assertRaises(RecipeError, msg=json.dumps(data)):
                normalize(data, self.dir)


class HighlightTests(unittest.TestCase):
    def test_best_window_finds_busy_part(self):
        scores = [0.1] * 20 + [0.9] * 8 + [0.1] * 20  # busy from 5s to 7s
        self.assertEqual(highlights.best_window(scores, 2.0), (5.0, 7.0))

    def test_best_window_short_clip_uses_everything(self):
        self.assertEqual(highlights.best_window([0.5] * 4, 3.0), (0.0, 1.0))

    def test_peak_moments_do_not_overlap(self):
        scores = [0.0] * 40
        scores[8] = scores[30] = 1.0
        peaks = highlights.peak_moments(scores, 1.0, 2)
        starts = sorted(p[1] for p in peaks)
        self.assertTrue(starts[0] <= 2.0 <= starts[0] + 1 and starts[1] <= 7.5 <= starts[1] + 1)


class MusicTests(unittest.TestCase):
    def test_same_seed_same_song(self):
        a, b = music.compose(20, "chill", seed=5), music.compose(20, "chill", seed=5)
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[1], b[1])

    def test_song_structure(self):
        bpm, bars, _ = music.compose(30, "upbeat", seed=1)
        self.assertTrue(112 <= bpm <= 128)
        self.assertGreaterEqual(len(bars) * 4 * 60 / bpm, 30)
        sections = [b["section"] for b in bars]
        self.assertEqual(sections[:2], ["intro", "intro"])
        self.assertEqual(sections[-1], "end")
        self.assertIn("drop", sections)

    def test_hook_starts_with_energy(self):
        bpm, bars, _ = music.compose(30, "epic", seed=1, hook_seconds=4)
        first_quiet = [b["section"] for b in bars].index("intro")
        self.assertGreaterEqual(first_quiet * 4 * 60 / bpm, 4)
        self.assertTrue(all(b["section"] == "drop" for b in bars[:first_quiet]))

    def test_unknown_mood(self):
        with self.assertRaises(ValueError):
            music.compose(10, "polka")


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        make_samples(cls.dir)
        music.generate(os.path.join(cls.dir, "music.m4a"), 8, "chill", seed=1, log=lambda *_: None)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir)

    def test_full_recipe(self):
        out = os.path.join(self.dir, "out.mp4")
        recipe = normalize({
            "output": out, "width": 320, "height": 240, "fps": 15,
            "music": {"file": "music.m4a", "volume": 0.2, "duck": False},
            "segments": [
                {"type": "title", "text": "Test: it's \"quoted\", 100%", "subtitle": "sub", "duration": 1},
                {"type": "clip", "file": "01_experiment_setup.mp4", "start": 1, "end": 3, "speed": 2,
                 "caption": "Fast forward"},
                {"type": "clip", "file": "03_results_vertical_phone.mp4", "end": 1, "caption": "No sound",
                 "caption_position": "top"},
                {"type": "clip", "file": "02_mixing_the_chemicals.mp4", "end": 1, "volume": 0},
                {"type": "image", "file": "05_class_photo.png", "duration": 1, "zoom": False},
                {"type": "image", "file": "05_class_photo.png", "duration": 1},
            ],
        }, self.dir)
        render(recipe, log=lambda *_: None)
        info = ffmpeg.probe(out)
        self.assertTrue(info["has_video"] and info["has_audio"])
        self.assertEqual((info["width"], info["height"]), (320, 240))
        # 1 + 2/2 + 1 + 1 + 1 + 1 seconds
        self.assertAlmostEqual(info["duration"], 6.0, delta=0.3)

    def test_auto_edit_with_hook_and_ai_music(self):
        out = os.path.join(self.dir, "auto.mp4")
        data = auto_recipe(self.dir, title="Auto", hook_text="Look!", best=2, max_clip=3,
                           output=out, music="ai", log=lambda *_: None)
        clips = [s["file"] for s in data["segments"] if s["type"] == "clip"]
        self.assertEqual(len(clips), 2)
        self.assertNotIn("03_results_vertical_phone.mp4", clips)  # no sound, least action
        data["width"], data["height"], data["fps"] = 320, 240, 15
        data["music"]["seed"] = 3
        recipe = plan.resolve(normalize(data, self.dir), log=lambda *_: None)
        hook = recipe["segments"][0]
        self.assertEqual(len(hook["shots"]), 4)
        first = next(s for s in recipe["segments"] if s["type"] == "clip")
        self.assertGreaterEqual(first["start"], 4.0)  # skipped the boring still start
        render(recipe, log=lambda *_: None)
        info = ffmpeg.probe(out)
        self.assertTrue(info["has_audio"])
        bpm = music.compose(1, "upbeat", 3)[0]
        beats = info["duration"] / (60 / bpm)
        self.assertAlmostEqual(beats, round(beats), delta=0.3)  # cut on the beat


if __name__ == "__main__":
    unittest.main()
