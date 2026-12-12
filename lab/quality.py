"""Bounded sample-quality measurements, independent of watermark detection."""
from __future__ import annotations

import math
from pathlib import Path
import re
import shutil
import subprocess
import uuid
from fractions import Fraction

from PIL import Image, ImageChops, ImageOps, ImageStat

MAX_PIXELS = 40_000_000
MAX_VIDEO_PIXELS = 8_388_608
MAX_SAMPLE_PIXELS = 36_000_000
MAX_SAMPLES = 12
TIMEOUT_SECONDS = 120
NOTE = "Quality scores measure distortion, not SynthID detection/removal, authenticity, or platform labeling."


def _result(status, reason=None, **values):
    result = {"status": status, "watermark_conclusion": "none", "notes": [NOTE], **values}
    if reason:
        result["reason"] = reason
    return result


def _rgb_image(path):
    with Image.open(path) as image:
        if image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
            raise ValueError("Quality measurement supports single images up to 40 megapixels")
        oriented = ImageOps.exif_transpose(image).convert("RGBA")
        background = Image.new("RGBA", oriented.size, "white")
        background.alpha_composite(oriented)
        return background.convert("RGB"), image.info.get("icc_profile")


def _image_scores(left, right):
    if left.size != right.size:
        return None
    diff = ImageChops.difference(left, right)
    statistics = ImageStat.Stat(diff)
    mae = sum(statistics.mean) / 3
    mse = sum(v * v for v in statistics.rms) / 3
    channels = diff.split()
    changed = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
    pixel_count = left.width * left.height
    return {"psnr_db": 10 * math.log10(255 * 255 / mse) if mse else None,
            "psnr_infinite": mse == 0, "mean_squared_error": mse,
            "mean_absolute_error": mae,
            "changed_pixel_fraction": 1 - changed.histogram()[0] / pixel_count,
            "sample_range": [0, 255], "size": list(left.size)}


def _number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite media value")
    return result


def _video_description(media):
    stream = next((s for s in media.get("streams", []) if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    if stream is None:
        raise ValueError("No main playable video stream")
    fps = float(Fraction(stream.get("avg_frame_rate", "0/1")))
    nominal_fps = float(Fraction(stream.get("r_frame_rate", "0/1")))
    if not (0 < fps <= 120) or abs(fps - nominal_fps) > 1e-6:
        raise ValueError("Matching constant frame cadence cannot be established (supported range: up to 120 fps)")
    frames = int(stream.get("nb_frames") or stream.get("nb_read_frames") or 0)
    if not 0 < frames <= 216000:
        raise ValueError("A known frame count of 1–216000 is required; no estimated alignment is used")
    duration = _number(stream.get("duration") or media.get("duration"))
    if not 0 < duration <= 1800:
        raise ValueError("A finite video duration up to 30 minutes is required")
    width, height = int(stream.get("width", 0)), int(stream.get("height", 0))
    if min(width, height) <= 0 or width * height > MAX_VIDEO_PIXELS:
        raise ValueError("Sampled video quality supports positive frame sizes up to 8 megapixels")
    rotation = _number(stream.get("tags", {}).get("rotate", 0))
    for item in stream.get("side_data_list", []):
        if "rotation" in item:
            rotation = _number(item["rotation"])
    if rotation % 90:
        raise ValueError("Non-right-angle rotation requires a separate display-aware comparison")
    if int(rotation) % 180:
        width, height = height, width
    sar = stream.get("sample_aspect_ratio", "1:1")
    if sar not in {"1:1", "0:1", "N/A", None}:
        raise ValueError("Non-square pixels require a separate display-aware comparison")
    if stream.get("color_transfer") in {"smpte2084", "arib-std-b67"}:
        raise ValueError("HDR needs a calibrated quality workflow")
    return {"index": int(stream["index"]), "fps": fps, "frames": frames,
            "duration": duration, "width": width, "height": height,
            "color": {key: stream.get(key) for key in ("color_space", "color_range", "color_transfer", "color_primaries")}}


def _ffrun(arguments):
    try:
        result = subprocess.run(arguments, capture_output=True, timeout=TIMEOUT_SECONDS,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Quality measurement timed out after 120 seconds") from exc
    stderr = result.stderr.decode("utf-8", "replace")
    if result.returncode:
        raise ValueError("Quality measurement failed: " + stderr[-1200:])
    return stderr


def _extract(ffmpeg, path, stream, indices, folder):
    folder.mkdir()
    expression = "+".join(f"eq(n\\,{i})" for i in indices)
    log = _ffrun([ffmpeg, "-hide_banner", "-nostdin", "-nostats", "-loglevel", "info", "-copyts",
                  "-threads", "2", "-protocol_whitelist", "file,pipe", "-i", str(path),
                  "-map", f"0:{stream['index']}", "-filter_threads", "1",
                  "-vf", f"select={expression},showinfo", "-fps_mode", "passthrough",
                  "-frames:v", str(len(indices)), "-threads", "1", "-pix_fmt", "rgb24", str(folder / "%03d.png")])
    times = [float(t) for t in re.findall(r"\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([-+\d.eE]+)", log)]
    files = sorted(folder.glob("*.png"))
    if len(files) != len(indices) or len(times) != len(indices) or any(not math.isfinite(t) for t in times):
        raise ValueError("Could not verify every sampled frame and timestamp")
    return files, times


def _frame_metric(ffmpeg, left, right):
    graph = "[0:v]format=gbrp,split=2[a][b];[1:v]format=gbrp,split=2[c][d];[a][c]ssim[s];[b][d]psnr[p]"
    log = _ffrun([ffmpeg, "-hide_banner", "-nostdin", "-nostats", "-loglevel", "info",
                  "-i", str(left), "-i", str(right), "-filter_complex_threads", "1",
                  "-lavfi", graph, "-map", "[s]", "-map", "[p]", "-f", "null", "-"])
    ssim = re.search(r"SSIM .*?All:([-+\d.eE]+)", log)
    psnr = re.search(r"PSNR .*?average:([-+\d.eE]+|inf)", log)
    if not ssim or not psnr:
        raise ValueError("FFmpeg did not return SSIM and PSNR")
    value = float(psnr.group(1))
    return {"ssim": float(ssim.group(1)), "psnr_db": value if math.isfinite(value) else None,
            "psnr_infinite": math.isinf(value)}


def _video_quality(src, dst, before_media, after_media):
    try:
        left, right = _video_description(before_media), _video_description(after_media)
    except (ValueError, TypeError, ZeroDivisionError, KeyError) as exc:
        return _result("not_comparable", str(exc), scope="Sampled main video stream")
    if (left["width"], left["height"]) != (right["width"], right["height"]):
        return _result("not_comparable", "Display dimensions differ; no resizing was applied")
    if left["frames"] != right["frames"] or abs(left["fps"] - right["fps"]) > 1e-6:
        return _result("not_comparable", "Frame count or declared cadence differs; no frame alignment was applied")
    if abs(left["duration"] - right["duration"]) > max(0.002, 0.01 / left["fps"]):
        return _result("not_comparable", "Video durations differ; no trimming was applied")
    samples = min(MAX_SAMPLES, left["frames"], max(1, MAX_SAMPLE_PIXELS // (left["width"] * left["height"])))
    indices = sorted({round(i * (left["frames"] - 1) / (samples - 1)) for i in range(samples)}) if samples > 1 else [0]
    from .engine import executable
    ffmpeg = executable("ffmpeg")
    scratch = Path(dst).parent / (".quality-" + uuid.uuid4().hex)
    scratch.mkdir()
    try:
        originals, times_a = _extract(ffmpeg, src, left, indices, scratch / "a")
        outputs, times_b = _extract(ffmpeg, dst, right, indices, scratch / "b")
        if any(abs(a - b) > 0.0001 for a, b in zip(times_a, times_b)):
            return _result("not_comparable", "Decoded sample timestamps differ; no timestamp realignment was applied",
                           frame_indices=indices, original_timestamps=times_a, output_timestamps=times_b)
        measurements = []
        for index, timestamp, original, output in zip(indices, times_a, originals, outputs):
            with Image.open(original) as a, Image.open(output) as b:
                if a.size != b.size:
                    return _result("not_comparable", "Decoded sample sizes differ; no resizing was applied")
            measurement = _frame_metric(ffmpeg, original, output)
            measurement.update(frame_index=index, timestamp_seconds=timestamp)
            measurements.append(measurement)
        mean_relative_mse = sum(0 if m["psnr_infinite"] else 10 ** (-m["psnr_db"] / 10) for m in measurements) / len(measurements)
        return _result("measured", scope="Deterministic frame-index samples of the first main playable video stream; no audio or unsampled-frame quality measurement",
                       sample_count=len(measurements), total_frames=left["frames"], samples=measurements,
                       mean_ssim=sum(m["ssim"] for m in measurements) / len(measurements),
                       psnr_db=-10 * math.log10(mean_relative_mse) if mean_relative_mse else None,
                       psnr_infinite=mean_relative_mse == 0, color_metadata_match=left["color"] == right["color"],
                       comparison="FFmpeg SSIM and PSNR on 8-bit planar RGB decoded samples; uncalibrated, not perceptual or color-managed visual equivalence",
                       alignment="Same declared rate, frame count, display size, duration and sampled timestamps; no resizing, fps conversion or timestamp realignment",
                       duration_tolerance_seconds=max(0.002, 0.01 / left["fps"]), timestamp_tolerance_seconds=0.0001)
    finally:
        # Scratch is created here under the requested output folder; never follow a link.
        if scratch.exists() and not scratch.is_symlink() and scratch.resolve().parent == Path(dst).parent.resolve():
            shutil.rmtree(scratch)


def measure_quality(src, dst, kind, before_media, after_media):
    """Return JSON-safe measured/not_comparable/error results, never a watermark verdict.

    Media dictionaries are the engine scan's ``media`` values. Video needs its
    complete ffprobe stream list (index/rates/count/duration/dimensions/rotation).
    A missing frame count yields not_comparable, never guessed alignment.
    """
    try:
        if kind == "image":
            left, profile_a = _rgb_image(src)
            right, profile_b = _rgb_image(dst)
            scores = _image_scores(left, right)
            if scores is None:
                return _result("not_comparable", "Display dimensions differ; no resizing was applied",
                               original_size=list(left.size), output_size=list(right.size))
            return _result("measured", scope="All displayed image pixels after EXIF orientation and alpha compositing on white",
                           comparison="Uncalibrated 8-bit RGB samples; no ICC color transform; PSNR is infinite when MSE is zero",
                           color_profiles_match=profile_a == profile_b, **scores)
        if kind == "video":
            return _video_quality(Path(src), Path(dst), before_media, after_media)
        return _result("not_comparable", "Unsupported media kind")
    except Exception as exc:
        return _result("error", type(exc).__name__ + ": " + str(exc)[:1500])
