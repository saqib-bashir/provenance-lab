"""Preservation and unsupported-media edge cases."""
from io import BytesIO
from pathlib import Path
import shutil
import subprocess

import pytest
from PIL import Image, ImageOps
from lab import engine


def test_oriented_jpeg_bakes_rotation_without_changing_display_samples(tmp_path):
    source = tmp_path / "rotated.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (30, 20), (71, 19, 136)).save(source, exif=exif)
    report, output = engine.execute(source, tmp_path, "metadata_copy", "medium", {}, lambda _: None)
    assert output.suffix == ".png"
    assert report["after"]["media"]["width"] == 20
    assert report["after"]["media"]["height"] == 30
    assert report["verification"]["pixel_identical"]


@pytest.mark.parametrize("mode,transparency", [("P", 0), ("P", bytes([0, 128, 255])), ("RGB", (12, 34, 56)), ("L", 0)])
def test_oriented_png_preserves_palette_and_trns_transparency(tmp_path, mode, transparency):
    source = tmp_path / "oriented-transparent.png"
    image = Image.new(mode, (3, 2))
    if mode == "P":
        image.putpalette([12, 34, 56, 78, 90, 123, 220, 180, 140] + [0, 0, 0] * 253)
        image.putdata([0, 1, 2, 2, 1, 0])
    elif mode == "RGB":
        image.putdata([(12, 34, 56), (78, 90, 123), (220, 180, 140)] * 2)
    else:
        image.putdata([0, 128, 255, 255, 128, 0])
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = "Fixture author"
    image.save(source, transparency=transparency, exif=exif)
    original = source.read_bytes()
    with Image.open(source) as saved:
        expected = ImageOps.exif_transpose(saved).convert("RGBA")
        assert expected.getchannel("A").getextrema() == (0, 255)
    report, output = engine.execute(source, tmp_path, "metadata_copy", "medium", {}, lambda _: None)
    with Image.open(output) as copied:
        assert copied.mode == "RGBA"
        assert copied.size == (2, 3)
        assert copied.tobytes() == expected.tobytes()
        assert not copied.getexif()
    assert report["verification"]["pixel_identical"] is True
    assert report["verification"]["original_unchanged"] is True
    assert source.read_bytes() == original


def test_progressive_jpeg_preserves_decoded_samples(tmp_path):
    source = tmp_path / "progressive.jpg"
    exif = Image.Exif()
    exif[315] = "test author"
    Image.new("RGB", (57, 41), (150, 40, 90)).save(source, progressive=True, exif=exif)
    report, _ = engine.execute(source, tmp_path, "metadata_copy", "medium", {}, lambda _: None)
    assert report["verification"]["pixel_identical"]
    assert not any(row["key"] == "Artist" for row in report["after"]["metadata"])


def test_animated_webp_rejected(tmp_path):
    source = tmp_path / "animation.webp"
    Image.new("RGB", (16, 16), "red").save(source, save_all=True, append_images=[Image.new("RGB", (16, 16), "blue")], duration=100)
    with pytest.raises(ValueError, match="Animated"):
        engine.scan(source)


@pytest.mark.parametrize("extension,codec", [(".mkv", "libx264"), (".webm", "libvpx-vp9")])
def test_stream_copy_other_video_containers(tmp_path, extension, codec):
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg required")
    source = tmp_path / ("source" + extension)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=64x48:r=10", "-t", "0.4", "-c:v", codec, "-metadata", "title=research fixture", "-y", str(source)], check=True, timeout=30)
    report, _ = engine.execute(source, tmp_path, "metadata_copy", "medium", {}, lambda _: None)
    assert report["verification"]["packet_hashes_identical"]
    assert report["verification"]["decoded"]
    assert not any(row["key"].lower() == "title" for row in report["after"]["metadata"])


def test_nonfinite_video_duration_rejected(tmp_path, monkeypatch):
    source = tmp_path / "nan.mp4"
    source.write_bytes(b"test")
    monkeypatch.setattr(engine, "probe", lambda _: {"format": {"format_name": "mov,mp4", "duration": "nan"}, "streams": [{"index": 0, "codec_type": "video", "width": 64, "height": 48}]})
    with pytest.raises(ValueError, match="duration"):
        engine.scan(source)


def test_video_inspection_does_not_claim_failed_decode(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    monkeypatch.setattr(engine, "scan", lambda *_: {"kind": "video"})
    report, _ = engine.execute(source, tmp_path, "inspect", "medium", {}, lambda _: None)
    assert "decoded" not in report["verification"]
    assert "headers only" in report["verification"]["scope"]
