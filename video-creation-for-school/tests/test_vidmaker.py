import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vidmaker import RecipeError, auto_recipe, normalize, render  # noqa: E402
from vidmaker import ffmpeg  # noqa: E402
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
        r = auto_recipe(self.dir, title="Hi", max_clip=5)
        kinds = [s["type"] for s in r["segments"]]
        self.assertEqual(kinds, ["title", "image", "clip", "title"])
        self.assertEqual(r["segments"][2]["max_length"], 5)
        self.assertEqual(r["music"]["file"], "song.mp3")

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
        ]
        for data in bad:
            with self.assertRaises(RecipeError, msg=json.dumps(data)):
                normalize(data, self.dir)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        make_samples(cls.dir)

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
                {"type": "image", "file": "04_class_photo.png", "duration": 1, "zoom": False},
                {"type": "image", "file": "04_class_photo.png", "duration": 1},
            ],
        }, self.dir)
        render(recipe, log=lambda *_: None)
        info = ffmpeg.probe(out)
        self.assertTrue(info["has_video"] and info["has_audio"])
        self.assertEqual((info["width"], info["height"]), (320, 240))
        # 1 + 2/2 + 1 + 1 + 1 + 1 seconds
        self.assertAlmostEqual(info["duration"], 6.0, delta=0.3)


if __name__ == "__main__":
    unittest.main()
