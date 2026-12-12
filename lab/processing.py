"""Local two-stage distribution simulations; these are research presets.

The settings below are not measurements of Instagram, TikTok, or another service.
Encoding maps ordinary metadata where the muxer supports it, but does not copy or
re-sign embedded C2PA manifests. Each intermediate is retained and inspected.
"""
from __future__ import annotations

from copy import deepcopy
from fractions import Fraction
import math
from pathlib import Path
import re


CLIENT = {"container": "mp4", "video_codec": "h264", "audio_codec": "aac",
          "max_short_edge": 1080, "max_long_edge": 1920, "fps": 30,
          "video_bitrate_kbps": 6000, "maxrate_kbps": 8000, "buffer_kbits": 12000,
          "gop_frames": 60, "audio_bitrate_kbps": 192}


def _profile(label, description, delivery):
    return {"label": label, "description": description, "simulation": True,
            "client": deepcopy(CLIENT), "delivery": {"fps": 30, "gop_frames": 60, **delivery}}


PROFILES = {
    "mobile_720p": _profile("Mobile 720p H.264", "1080p-bound client encode, then a 720p-bound H.264 delivery encode.",
        {"container": "mp4", "video_codec": "h264", "audio_codec": "aac", "max_short_edge": 720,
         "max_long_edge": 1280, "video_bitrate_kbps": 2500, "maxrate_kbps": 3500,
         "buffer_kbits": 5000, "audio_bitrate_kbps": 128}),
    "mobile_1080p": _profile("Mobile 1080p H.264", "Two 1080p-bound H.264 encodes with a lower delivery bitrate.",
        {"container": "mp4", "video_codec": "h264", "audio_codec": "aac", "max_short_edge": 1080,
         "max_long_edge": 1920, "video_bitrate_kbps": 4500, "maxrate_kbps": 6000,
         "buffer_kbits": 9000, "audio_bitrate_kbps": 192}),
    "vp9_720p": _profile("Mobile 720p VP9", "1080p-bound H.264 client encode, then a 720p-bound VP9/Opus WebM delivery encode.",
        {"container": "webm", "video_codec": "vp9", "audio_codec": "opus", "max_short_edge": 720,
         "max_long_edge": 1280, "video_bitrate_kbps": 1600, "maxrate_kbps": 2400,
         "buffer_kbits": 3200, "audio_bitrate_kbps": 128}),
}

PIPELINE_LIMITATIONS = [
    "These are explicit local research settings, not the exact settings or behavior of Instagram, TikTok, or any other platform. No content is uploaded.",
    "Ordinary mapped global and selected-stream tags are retained where the output muxer supports them; tags can change or be omitted during encoding.",
    "C2PA manifests are not transferred or re-signed. Encoding alone can lose embedded credentials, even when explicit stripping is disabled.",
    "Only the first main playable video and first audio stream are encoded. Subtitles, attachments, other streams, and chapters are omitted.",
    "Both stages are lossy, normalize to square pixels and 30 fps, and downmix audio above two channels to stereo at 48 kHz. Mono is kept mono.",
    "Geometry is fitted without cropping or upscaling; even-dimension rounding can change aspect ratio by less than two pixels per edge. Reported rotation is applied, then cleared.",
    "Quality measurements may be not_comparable when frame cadence, dimensions, or duration changes. No resizing or alignment is introduced to manufacture a quality score.",
    "No pixel/audio watermark removal or platform labeling outcome follows from this simulation. Detector evidence must be measured separately.",
]


def public_profiles():
    return [{"id": key, **deepcopy(value)} for key, value in PROFILES.items()]


def _finite(value, label):
    try:
        number = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Unknown {label}") from exc
    if not math.isfinite(number):
        raise ValueError(f"Non-finite {label}")
    return number


def _video(media):
    result = next((s for s in media.get("streams", []) if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    if not result:
        raise ValueError("A main playable video stream is required")
    return result


def _rotation(stream):
    rotation = _finite(stream.get("tags", {}).get("rotate", 0), "rotation")
    for entry in stream.get("side_data_list", []):
        if "rotation" in entry:
            rotation = _finite(entry["rotation"], "rotation")
        if "displaymatrix" in entry:
            rows = re.findall(r"\d{8}:\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)", entry["displaymatrix"])
            if len(rows) != 3:
                raise ValueError("Unrecognized video display matrix")
            m = [int(v) for row in rows for v in row]
            if (any(m[i] not in {-65536, 0, 65536} for i in (0, 1, 3, 4))
                    or m[0] * m[4] - m[1] * m[3] != 65536 ** 2
                    or any(m[i] != 0 for i in (2, 5, 6, 7)) or m[8] != 1073741824):
                raise ValueError("Flipped, translated, or non-orthogonal display matrices need a separate geometry workflow")
    nearest = round(rotation / 90) * 90
    if abs(rotation - nearest) > 0.001:
        raise ValueError("Only right-angle display rotation is supported")
    return nearest % 360


def geometry(media, preset):
    """Return square-pixel fit that never enlarges either source pixel axis."""
    stream = _video(media)
    if stream.get("color_transfer") in {"smpte2084", "arib-std-b67"} or stream.get("color_primaries") == "bt2020":
        raise ValueError("HDR and BT.2020 video need a color-managed workflow; this simulation supports SDR only")
    if stream.get("field_order") not in {None, "unknown", "progressive"}:
        raise ValueError("Interlaced video requires explicit deinterlacing before this simulation")
    width, height = int(stream.get("width", 0)), int(stream.get("height", 0))
    if min(width, height) < 2 or width * height > 36_000_000:
        raise ValueError("Unsupported source frame dimensions")
    raw_sar = stream.get("sample_aspect_ratio", "1:1")
    try:
        sar = Fraction(1) if raw_sar in {None, "N/A", "0:1"} else Fraction(str(raw_sar).replace(":", "/"))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError("Invalid sample aspect ratio") from exc
    if sar <= 0 or sar > 100 or sar < Fraction(1, 100):
        raise ValueError("Unsupported sample aspect ratio")
    # For anamorphic inputs, shrink the complementary axis instead of enlarging pixels.
    display_width, display_height = float(width * sar), float(height)
    scale = min(1.0, 1 / float(sar))
    rotation = _rotation(stream)
    if rotation in {90, 270}:
        display_width, display_height = display_height, display_width
    scale = min(scale, preset["max_short_edge"] / min(display_width, display_height),
                preset["max_long_edge"] / max(display_width, display_height))
    target_width = int(math.floor(display_width * scale / 2)) * 2
    target_height = int(math.floor(display_height * scale / 2)) * 2
    if min(target_width, target_height) < 2:
        raise ValueError("Aspect ratio is too extreme for an even-sized fit")
    return {"width": target_width, "height": target_height, "rotation_applied_degrees": rotation,
            "source_sample_aspect_ratio": str(sar), "output_sample_aspect_ratio": "1:1",
            "source_display_aspect_ratio": display_width / display_height,
            "output_display_aspect_ratio": target_width / target_height,
            "crop": False, "upscale": False}


def _encode_command(source, output, inspection, preset):
    from .engine import executable
    media = inspection["media"]
    plan = geometry(media, preset)
    video = _video(media)
    audio = next((s for s in media.get("streams", []) if s.get("codec_type") == "audio"), None)
    command = [executable("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "2",
               "-protocol_whitelist", "file,pipe", "-i", str(source), "-map", f"0:{video['index']}"]
    if audio:
        command += ["-map", f"0:{audio['index']}"]
    command += ["-map_metadata", "0", "-map_metadata:s:v:0", f"0:s:{video['index']}",
                "-map_chapters", "-1", "-metadata:s:v:0", "rotate=0", "-filter_threads", "1",
                "-vf", f"scale={plan['width']}:{plan['height']}:flags=lanczos,setsar=1,fps=30",
                "-fps_mode", "cfr", "-r", "30", "-pix_fmt", "yuv420p", "-g", str(preset["gop_frames"]),
                "-b:v", f"{preset['video_bitrate_kbps']}k", "-maxrate", f"{preset['maxrate_kbps']}k",
                "-bufsize", f"{preset['buffer_kbits']}k", "-threads", "2"]
    if preset["video_codec"] == "h264":
        command += ["-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-sc_threshold", "0",
                    "-keyint_min", str(preset["gop_frames"]), "-movflags", "+faststart+use_metadata_tags"]
    else:
        command += ["-c:v", "libvpx-vp9", "-deadline", "good", "-cpu-used", "4", "-row-mt", "1"]
    if audio:
        channels = int(audio.get("channels") or 0)
        if channels <= 0:
            raise ValueError("Audio channel count must be known")
        command += ["-map_metadata:s:a:0", f"0:s:{audio['index']}", "-c:a", "aac" if preset["audio_codec"] == "aac" else "libopus",
                    "-b:a", f"{preset['audio_bitrate_kbps']}k", "-ar", "48000", "-ac", str(min(channels, 2))]
    command += ["-n", str(output)]
    return command, plan, audio


def _verify_encoded(path, previous, inspection, preset, plan, expected_audio):
    from .engine import ffargs, run
    streams = inspection["media"]["streams"]
    videos = [s for s in streams if s.get("codec_type") == "video"]
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    if len(videos) != 1 or len(audios) != (1 if expected_audio else 0) or len(streams) != len(videos) + len(audios):
        raise ValueError("Encoded output stream layout does not match the selected input streams")
    video = videos[0]
    if video.get("codec_name") != preset["video_codec"] or (video.get("width"), video.get("height")) != (plan["width"], plan["height"]):
        raise ValueError("Encoded output codec or dimensions do not match the requested profile")
    if video.get("sample_aspect_ratio", "1:1") not in {"1:1", "N/A"} or _rotation(video) != 0:
        raise ValueError("Encoded output has unexpected aspect ratio or rotation")
    rate = float(Fraction(video.get("avg_frame_rate", "0/1")))
    if abs(rate - 30) > 0.001:
        raise ValueError("Encoded output does not report the required 30 fps cadence")
    if audios:
        audio = audios[0]
        if (audio.get("codec_name") != preset["audio_codec"] or int(audio.get("sample_rate", 0)) != 48000
                or audio.get("channels") != min(int(expected_audio["channels"]), 2)):
            raise ValueError("Encoded audio does not match the requested codec/rate/channels")
    duration_delta = _finite(inspection["media"]["duration"], "output duration") - _finite(previous["media"]["duration"], "input duration")
    if abs(duration_delta) > 0.15:
        raise ValueError("Encoded output duration changed by more than the 150 ms codec/frame rounding tolerance")
    old_video, new_video = _video(previous["media"]), videos[0]
    if old_video.get("duration") is not None and new_video.get("duration") is not None:
        if abs(_finite(new_video["duration"], "video duration") - _finite(old_video["duration"], "video duration")) > 0.15:
            raise ValueError("Encoded video duration changed unexpectedly")
    args = ffargs(path)
    run(args[:4] + ["-xerror"] + args[4:] + ["-map", "0:v:0", "-map", "0:a:0?", "-f", "null", "-"])
    return {"decoded": True, "streams_verified": True, "duration_delta_seconds": duration_delta,
            "duration_tolerance_seconds": 0.15, "geometry": plan, "reported_frame_rate": rate,
            "audio_present": bool(audios), "scope": "Full video/audio decoding plus codec, stream, geometry and duration checks; this is not a watermark test"}


def _run_pipeline(source, folder, before, profile_id, strip_first, stage):
    from .containers import metadata_strip
    from .engine import digest, ffargs, packet_hashes, run, scan
    if profile_id not in PROFILES:
        raise ValueError("Unknown processing profile; use mobile_720p, mobile_1080p or vp9_720p")
    if before["kind"] != "video":
        raise ValueError("Two-stage distribution simulations accept videos only")
    profile = PROFILES[profile_id]
    geometry(before["media"], profile["client"])  # Validate before creating intermediates.
    source, folder = Path(source), Path(folder)
    if digest(source) != before["sha256"]:
        raise ValueError("Source no longer matches its original inspection hash")
    folder.mkdir(parents=True, exist_ok=True)
    pipeline = {"profile_id": profile_id, "profile_label": profile["label"], "strip_first": bool(strip_first),
                "simulation": True, "scope": "Local client encode followed by local delivery encode; no platform upload or detector claim",
                "settings": deepcopy(profile), "stages": [], "limitations": list(PIPELINE_LIMITATIONS)}
    current, inspection = source, before
    if strip_first:
        stage("Creating metadata-stripped input copy")
        stripped = folder / ("stage-00-stripped" + source.suffix.lower())
        command = None
        if source.suffix.lower() in {".mp4", ".mov", ".m4v"}:
            stripping = metadata_strip(source, stripped)
        else:
            command = ffargs(source) + ["-map", "0:v?", "-map", "0:a?", "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1", "-c", "copy", "-n", str(stripped)]
            run(command)
            stripping = {"method": "Matroska/WebM metadata-copy remux", "notes": ["Video/audio packet payloads retained; subtitles, attachments, other data and chapters omitted"]}
        inspected = scan(stripped)
        a, b = packet_hashes(source), packet_hashes(stripped)
        if a != b:
            raise ValueError("Stripped input failed encoded video/audio packet preservation verification")
        args = ffargs(stripped)
        run(args[:4] + ["-xerror"] + args[4:] + ["-map", "0:v?", "-map", "0:a?", "-f", "null", "-"])
        entry = {"id": "stripped", "label": "Metadata-stripped input", "input_sha256": before["sha256"], "inspection": inspected,
                 "verification": {"decoded": True, "packet_hashes_identical": True, "original_packet_hashes": a, "output_packet_hashes": b},
                 "metadata_transform": stripping}
        if command:
            entry["command"] = command
        pipeline["stages"].append(entry)
        current, inspection = stripped, inspected
    for stage_id, label, preset, filename in [
        ("client", "Client encode", profile["client"], "stage-01-client.mp4"),
        ("delivery", "Delivery encode", profile["delivery"], "output." + profile["delivery"]["container"]),
    ]:
        stage(f"Creating and verifying {label.lower()}")
        output = folder / filename
        if output.exists():
            raise ValueError("Pipeline output already exists; use a new job folder")
        command, plan, audio = _encode_command(current, output, inspection, preset)
        run(command)
        inspected = scan(output)
        verification = _verify_encoded(output, inspection, inspected, preset, plan, audio)
        if digest(current) != inspection["sha256"]:
            raise ValueError("Pipeline input changed during encoding")
        pipeline["stages"].append({"id": stage_id, "label": label, "input_sha256": inspection["sha256"],
                                   "inspection": inspected, "command": command, "verification": verification})
        current, inspection = output, inspected
    if digest(source) != before["sha256"]:
        raise ValueError("Original source changed during processing")
    return current, pipeline


def run_pipeline(source, folder, before, profile_id, strip_first, stage):
    """Verify source evidence on both success and failure; never modify it."""
    from .engine import digest
    original_hash = before["sha256"]
    try:
        return _run_pipeline(source, folder, before, profile_id, strip_first, stage)
    finally:
        try:
            unchanged = digest(source) == original_hash
        except OSError as exc:
            raise ValueError("Original source became unavailable during processing") from exc
        if not unchanged:
            raise ValueError("Original source changed during processing; results are not valid")
