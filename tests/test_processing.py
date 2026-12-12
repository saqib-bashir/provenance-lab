"""Real FFmpeg acceptance tests for the local two-stage research simulations."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import pytest

from lab.engine import digest, executable, execute, probe, run, scan
from lab.processing import PROFILES, geometry, public_profiles, run_pipeline


def source_video(folder, *, audio=True, size="128x96", rate=24, sar=None, transfer=None):
    path = folder / "source.mp4"
    command = [executable("ffmpeg"), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
               f"testsrc2=size={size}:rate={rate}:duration=1"]
    if audio:
        command += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1"]
    if sar:
        command += ["-vf", "setsar=" + sar]
    if transfer:
        # Set the encoded H.264 VUI explicitly. Some FFmpeg builds do not carry
        # the generic encoder color_trc/color_primaries flags into this fixture.
        command += ["-x264-params", f"colorprim=bt2020:transfer={transfer}:colormatrix=bt2020nc"]
    command += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-metadata", "title=Owned research test",
                "-metadata", "comment=ordinary mapped metadata", "-movflags", "+faststart", str(path)]
    run(command, 30)
    return path


def process(source, folder, profile="mobile_720p", strip=False):
    folder.mkdir()
    return execute(source, folder, "strip_social_transcode" if strip else "social_transcode", "medium",
                   {"filename": source.name, "model": "Generated test pattern"}, lambda _: None, profile=profile)


def media(width=1920, height=1080, sar="1:1", **changes):
    return {"streams": [{"index": 0, "codec_type": "video", "width": width, "height": height,
                         "sample_aspect_ratio": sar, "field_order": "progressive", **changes}]}


def test_profile_contract_and_defensive_copy():
    profiles = public_profiles()
    assert {p["id"] for p in profiles} == {"mobile_720p", "mobile_1080p", "vp9_720p"}
    assert all(p["simulation"] and p["client"]["fps"] == p["delivery"]["fps"] == 30 for p in profiles)
    profiles[0]["client"]["maxrate_kbps"] = 0
    assert PROFILES["mobile_720p"]["client"]["maxrate_kbps"] == 8000


def test_geometry_fit_even_dimensions_no_crop_or_upscale():
    preset = PROFILES["mobile_720p"]["delivery"]
    assert geometry(media(3840, 2160), preset)["width"] == 1280
    assert geometry(media(3840, 2160), preset)["height"] == 720
    portrait = geometry(media(2160, 3840), preset)
    assert (portrait["width"], portrait["height"]) == (720, 1280)
    small = geometry(media(81, 45), preset)
    assert (small["width"], small["height"]) == (80, 44)
    assert small["upscale"] is False and small["crop"] is False
    anamorphic = geometry(media(120, 80, "2:1"), preset)
    assert (anamorphic["width"], anamorphic["height"]) == (120, 40)


@pytest.mark.parametrize("changes", [{"color_transfer": "smpte2084"}, {"color_transfer": "arib-std-b67"},
                                     {"color_primaries": "bt2020"}, {"field_order": "tt"},
                                     {"side_data_list": [{"rotation": 45}]}])
def test_rejects_unsupported_color_interlace_or_rotation(changes):
    with pytest.raises(ValueError):
        geometry(media(**changes), PROFILES["mobile_720p"]["client"])


@pytest.mark.parametrize("profile,audio,codec,audio_codec,rate", [
    ("mobile_720p", True, "h264", "aac", 24), ("mobile_1080p", False, "h264", None, 24),
    ("vp9_720p", True, "vp9", "opus", 24), ("mobile_720p", False, "h264", None, 60),
])
def test_real_two_stage_encode_audio_silent_and_vp9(tmp_path, profile, audio, codec, audio_codec, rate):
    source = source_video(tmp_path, audio=audio, rate=rate)
    original_hash = digest(source)
    report, output = process(source, tmp_path / "job", profile)
    assert report["schema_version"] == "2.2"
    assert report["parameters"]["profile"] == profile
    assert report["pipeline"]["simulation"] is True
    assert [s["id"] for s in report["pipeline"]["stages"]] == ["client", "delivery"]
    assert (tmp_path / "job" / "stage-01-client.mp4").is_file()
    assert output.suffix == (".webm" if profile == "vp9_720p" else ".mp4")
    previous = original_hash
    for stage in report["pipeline"]["stages"]:
        assert stage["input_sha256"] == previous
        previous = stage["inspection"]["sha256"]
        assert stage["verification"]["decoded"] and stage["verification"]["streams_verified"]
        assert stage["verification"]["geometry"]["upscale"] is False
    streams = report["after"]["media"]["streams"]
    assert streams[0]["codec_name"] == codec
    assert streams[0]["avg_frame_rate"] == "30/1"
    assert (streams[0]["width"], streams[0]["height"]) == (128, 96)
    if audio:
        assert streams[1]["codec_name"] == audio_codec
        assert streams[1]["sample_rate"] == "48000"
        assert streams[1]["channels"] == 1  # Do not invent stereo channels.
    else:
        assert len(streams) == 1
    assert digest(source) == original_hash
    assert report["verification"]["original_unchanged"]
    assert report["quality"]["status"] == "not_comparable"  # 24/60 -> 30 fps, no manufactured alignment.


def test_direct_and_strip_first_preserve_same_encoding_recipe_but_different_tags(tmp_path):
    source = source_video(tmp_path)
    direct, _ = process(source, tmp_path / "direct")
    stripped, _ = process(source, tmp_path / "stripped", strip=True)
    assert [s["id"] for s in stripped["pipeline"]["stages"]] == ["stripped", "client", "delivery"]
    initial = stripped["pipeline"]["stages"][0]
    assert initial["verification"]["packet_hashes_identical"] is True
    assert (tmp_path / "stripped" / initial["inspection"]["name"]).is_file()
    assert direct["pipeline"]["settings"] == stripped["pipeline"]["settings"]
    assert any(t["key"].lower() == "title" for t in direct["after"]["metadata"])
    assert not any(t["key"].lower() == "title" for t in stripped["after"]["metadata"])
    assert direct["pipeline"]["strip_first"] is False
    assert stripped["pipeline"]["strip_first"] is True
    assert any("not transferred or re-signed" in note for note in direct["pipeline"]["limitations"])


def test_real_rotation_and_anamorphic_source_are_normalized_without_upscale(tmp_path):
    unrotated = source_video(tmp_path, audio=False, size="80x64", sar="2/1")
    rotated = tmp_path / "rotated.mp4"
    run([executable("ffmpeg"), "-hide_banner", "-loglevel", "error", "-display_rotation:v:0", "90", "-i", str(unrotated),
         "-c", "copy", str(rotated)], 30)
    assert probe(rotated)["streams"][0]["side_data_list"][0]["rotation"] == 90
    original_hash = digest(rotated)
    report, _ = process(rotated, tmp_path / "rotated-job")
    actual = report["after"]["media"]["streams"][0]
    assert (actual["width"], actual["height"]) == (32, 80)
    assert actual["sample_aspect_ratio"] == "1:1"
    assert all(s.get("rotation", 0) == 0 for s in actual.get("side_data_list", []))
    assert digest(rotated) == original_hash


def test_hdr_input_rejected_before_intermediates_and_original_unchanged(tmp_path):
    source = source_video(tmp_path, audio=False, transfer="smpte2084")
    assert probe(source)["streams"][0]["color_transfer"] == "smpte2084"
    original_hash = digest(source)
    with pytest.raises(ValueError, match="HDR"):
        process(source, tmp_path / "hdr-job")
    assert not list((tmp_path / "hdr-job").iterdir())
    assert digest(source) == original_hash


def test_invalid_profile_and_image_rejected_without_outputs(tmp_path):
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "blue").save(image)
    with pytest.raises(ValueError, match="Unknown processing profile"):
        execute(image, tmp_path / "bad-profile", "social_transcode", "medium", {}, lambda _: None, profile="unknown")
    with pytest.raises(ValueError, match="videos only"):
        execute(image, tmp_path / "image-job", "social_transcode", "medium", {}, lambda _: None)
    assert not (tmp_path / "bad-profile").exists()
    assert not (tmp_path / "image-job").exists()


def test_failed_pipeline_also_checks_original_and_leaves_evidence(tmp_path):
    source = source_video(tmp_path, audio=False)
    before = scan(source)
    original_hash = digest(source)
    with patch("lab.processing._run_pipeline", side_effect=ValueError("simulated encode failure")):
        with pytest.raises(ValueError, match="simulated encode failure"):
            run_pipeline(source, tmp_path / "failed", before, "mobile_720p", False, lambda _: None)
    assert digest(source) == original_hash
    # A concurrent source mutation must be surfaced even when the encoder also fails.
    def mutate(*args):
        source.write_bytes(source.read_bytes() + b"mutation")
        raise ValueError("encode failed")
    with patch("lab.processing._run_pipeline", side_effect=mutate):
        with pytest.raises(ValueError, match="Original source changed"):
            run_pipeline(source, tmp_path / "failed", before, "mobile_720p", False, lambda _: None)
