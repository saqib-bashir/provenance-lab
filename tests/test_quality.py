import shutil
import unittest
import uuid
from pathlib import Path

from PIL import Image
from lab.quality import measure_quality


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.root = (Path.cwd() / ".quality-test-tmp" / uuid.uuid4().hex).resolve()
        self.root.mkdir(parents=True)

    def tearDown(self):
        if self.root.parent.name == ".quality-test-tmp":
            shutil.rmtree(self.root)
        if not any(self.root.parent.iterdir()):
            self.root.parent.rmdir()

    def pair(self, color_a, color_b, size_b=(16, 16)):
        left, right = self.root / "a.png", self.root / "b.png"
        Image.new("RGB", (16, 16), color_a).save(left)
        Image.new("RGB", size_b, color_b).save(right)
        return left, right

    def test_identical_image(self):
        a, b = self.pair((20, 40, 60), (20, 40, 60))
        score = measure_quality(a, b, "image", {}, {})
        self.assertEqual(score["status"], "measured")
        self.assertTrue(score["psnr_infinite"])
        self.assertEqual(score["changed_pixel_fraction"], 0)
        self.assertEqual(score["mean_absolute_error"], 0)

    def test_altered_image_scores_are_measured(self):
        a, b = self.pair((10, 10, 10), (20, 20, 20))
        score = measure_quality(a, b, "image", {}, {})
        self.assertEqual(score["mean_absolute_error"], 10)
        self.assertEqual(score["mean_squared_error"], 100)
        self.assertEqual(score["changed_pixel_fraction"], 1)
        self.assertAlmostEqual(score["psnr_db"], 28.1308036, places=5)

    def test_image_size_mismatch_is_not_resized(self):
        a, b = self.pair("red", "red", (8, 8))
        self.assertEqual(measure_quality(a, b, "image", {}, {})["status"], "not_comparable")

    def test_alpha_composited_on_white(self):
        a, b = self.pair("white", "white")
        Image.new("RGBA", (16, 16), (255, 0, 0, 0)).save(a)
        self.assertTrue(measure_quality(a, b, "image", {}, {})["psnr_infinite"])

    def test_unknown_video_frame_count_is_not_guessed(self):
        stream = {"index": 0, "codec_type": "video", "width": 64, "height": 64,
                  "avg_frame_rate": "25/1", "r_frame_rate": "25/1", "duration": "1"}
        media = {"streams": [stream]}
        self.assertEqual(measure_quality("none", "none", "video", media, media)["status"], "not_comparable")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools required")
    def test_short_video_identical_samples(self):
        from lab.engine import probe, run, executable
        a, b = self.root / "a.mp4", self.root / "b.mp4"
        run([executable("ffmpeg"), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
             "testsrc2=size=64x64:rate=4:duration=1", "-c:v", "libx264", str(a)])
        shutil.copyfile(a, b)
        data = probe(a)
        media = {"duration": float(data["format"]["duration"]), "streams": data["streams"]}
        score = measure_quality(a, b, "video", media, media)
        self.assertEqual(score["status"], "measured", score)
        self.assertEqual(score["sample_count"], 4)
        self.assertAlmostEqual(score["mean_ssim"], 1, places=6)
        self.assertTrue(score["psnr_infinite"])
        self.assertEqual([s["timestamp_seconds"] for s in score["samples"]], [0, .25, .5, .75])
        self.assertFalse(list(self.root.glob(".quality-*")))


if __name__ == "__main__":
    unittest.main()
