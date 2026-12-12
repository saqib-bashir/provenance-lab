"""Regression checks for verified stream preservation."""
import shutil
import subprocess

import pytest

from lab import engine, lossless


def test_ledger_preserves_timing_and_detects_sample_changes():
    def summarize(tick, pts, duration, payload="f"):
        return lossless.summarize([f"#tb 0: 1/{tick}", f"0, 0, {pts}, {duration}, 8, " + payload * 64],
                                  [{"codec_type": "video"}])
    assert summarize(30, 1, 1) == summarize(60, 2, 2)
    assert summarize(30, 1, 1) != summarize(30, 2, 1)
    assert summarize(30, 1, 1) != summarize(30, 1, 1, "e")
    with pytest.raises(ValueError):
        lossless.summarize([], [{"codec_type": "audio"}])


@pytest.mark.parametrize("ext,codec", [("mp4", "libx264"), ("mov", "libx264"), ("m4v", "libx264"),
                                       ("mkv", "libx264"), ("webm", "libvpx-vp9")])
def test_video_container_matrix(tmp_path, ext, codec):
    if not shutil.which("ffmpeg"):
        pytest.skip("Requires FFmpeg")
    src = tmp_path / ("source." + ext)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=64x48:r=10",
                    "-t", "0.5", "-c:v", codec, "-metadata", "title=generated fixture",
                    "-metadata:s:v:0", "title=private title", str(src)], check=True, timeout=30)
    report, output = engine.execute(src, tmp_path, "verified_video", "medium",
                                    {"model": "Custom generator"}, lambda _: None)
    assert output.suffix == src.suffix
    proof = report["verification"]
    assert proof["decoded_hashes_identical"] and proof["timing_identical"]
    assert proof["original_tracks"][0]["frames_or_blocks"] == 5
    assert all("generated fixture" not in tag["value"] and "private title" not in tag["value"]
               for tag in report["after"]["metadata"])


def test_verification_failure_never_publishes_a_copy(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("Requires FFmpeg")
    src = tmp_path / "source.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=32x24:r=4",
                    "-t", "0.5", "-c:v", "libx264", str(src)], check=True)
    before = engine.scan(src)
    monkeypatch.setattr(lossless, "inspect_streams", lambda path, *_: [path.name])
    with pytest.raises(ValueError, match="timing differed"):
        lossless.clean(src, tmp_path, before, lambda _: None)
    assert engine.digest(src) == before["sha256"]
    assert list(tmp_path.iterdir()) == [src]


def test_two_audio_tracks_and_subtitle_accounting(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("Requires FFmpeg")
    src = tmp_path / "multi.mp4"
    subtitle = tmp_path / "fixture.srt"
    subtitle.write_text("1\n00:00:00,000 --> 00:00:00,400\nfixture\n", encoding="utf8")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=64x48:r=10",
                    "-f", "lavfi", "-i", "sine=f=400:r=44100",
                    "-f", "lavfi", "-i", "sine=f=800:r=44100", "-i", str(subtitle),
                    "-map", "0:v", "-map", "1:a", "-map", "2:a", "-map", "3:s",
                    "-t", "0.5", "-c:v", "libx264", "-c:a", "aac", "-c:s", "mov_text", str(src)],
                   check=True, timeout=30)
    report, output = engine.execute(src, tmp_path, "verified_video", "medium", {}, lambda _: None)
    assert report["transform"]["omitted_streams"] == [{"index": 3, "type": "subtitle"}]
    first, second = report["verification"]["output_tracks"][1:]
    assert first["decoded_sha256"] != second["decoded_sha256"]
    assert output.exists()


def test_streamhash_formats_and_rejection():
    streams = [{"codec_type": "video"}, {"codec_type": "audio"}]
    a, b = "a" * 64, "b" * 64
    old = f"0,v,SHA256={a}\n1,a,SHA256={b}"
    new = f"#format: stream checksums\n#version: 2\n#hash: SHA256\n0, 1345, {a}, S=1, 16, {b}\n1, 20, {b}"
    assert lossless.encoded_digests(old, streams) == lossless.encoded_digests(new, streams) == [a, b]
    for bad in (new.replace("SHA256", "SHA512"), old[:-1], old.replace("1,a", "0,a"), ""):
        with pytest.raises(ValueError):
            lossless.encoded_digests(bad, streams)


def test_webm_opus_preroll_preserved(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("Requires FFmpeg")
    source = tmp_path / "opus.webm"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=80x48:r=12:d=1",
                    "-f", "lavfi", "-i", "sine=f=880:r=48000:d=1", "-c:v", "libvpx-vp9",
                    "-c:a", "libopus", str(source)], check=True, timeout=30)
    report, _ = engine.execute(source, tmp_path, "verified_video", "medium", {}, lambda _: None)
    assert report["verification"]["timing_identical"]
    assert len(report["verification"]["output_tracks"]) == 2
