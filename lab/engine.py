"""Measured media inspection and non-destructive research transformations."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

from PIL import Image, ImageOps, ExifTags
from .containers import metadata_strip
from .assessments import assess
from .quality import measure_quality
from .signals import image_source_types, source_declarations

Image.MAX_IMAGE_PIXELS = 40_000_000
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS
LIMITATIONS = [
    "Built-in inspection does not test SynthID. See separately attributed detector evidence for any compatible test; metadata inspection and transcoding cannot establish its presence or removal.",
    "TikTok labeling is not predicted. A missing platform label is not proof of absent watermarks or human origin.",
    "C2PA presence is independent of AI origin. Parsing errors and unsupported formats are not negative results. See raw SDK validation details.",
    "Remote manifests, live certificate revocation, external sidecars, soft bindings, and provenance recovery services are not queried. Original files and sidecars are never edited.",
    "Metadata removal has a stated format-specific scope. Codec payloads, color data, visible marks, and invisible watermarks may retain identifying information.",
]


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def executable(name):
    configured = os.environ.get("LAB_" + name.upper())
    found = configured or shutil.which(name)
    if not found or not Path(found).is_file():
        raise ValueError(f"{name} is unavailable. Install FFmpeg and add its bin folder to PATH.")
    return str(found)


def run(args, timeout=1200):
    try:
        p = subprocess.run([str(a) for a in args], capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Media operation exceeded {timeout} seconds; job stopped.") from exc
    if p.returncode:
        raise ValueError(p.stderr.decode("utf-8", "replace")[-2500:] or "Media operation failed")
    return p.stdout.decode("utf-8", "replace")


def ffargs(path):
    return [executable("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", str(path)]


def probe(path):
    return json.loads(run([executable("ffprobe"), "-v", "error", "-protocol_whitelist", "file,pipe", "-show_format", "-show_streams", "-show_chapters", "-of", "json", str(path)], 60))


def c2pa_inspect(path):
    try:
        return json.loads(run([sys.executable, "-m", "lab.c2pa_worker", str(path)], 60))
    except Exception as exc:
        return {"status": "error", "detail": str(exc)[:1000]}


def text_value(value):
    if isinstance(value, bytes):
        return f"{len(value)} bytes; SHA-256 {hashlib.sha256(value).hexdigest()}"
    return str(value)[:4000]


def image_pixels(path):
    with Image.open(path) as img:
        display = ImageOps.exif_transpose(img)
        canonical = display.convert("RGBA")
        h = hashlib.sha256(canonical.tobytes()).hexdigest()
        return {"sha256": h, "size": list(canonical.size), "mode": canonical.mode}


def scan(path, display_name=None):
    path = Path(path)
    if path.suffix.lower() not in EXTENSIONS:
        raise ValueError("Unsupported file format")
    tags, warnings = [], []
    if path.suffix.lower() in IMAGE_EXTENSIONS:
        kind = "image"
        with Image.open(path) as img:
            expected = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}[path.suffix.lower()]
            if img.format != expected:
                raise ValueError("Image content does not match its file extension")
            if getattr(img, "n_frames", 1) != 1:
                raise ValueError("Animated images are not supported; export an individual still or a video.")
            if img.width * img.height > Image.MAX_IMAGE_PIXELS:
                raise ValueError("Image exceeds the 40 megapixel processing limit")
            img.load()
            media = {"width": img.width, "height": img.height, "format": img.format, "mode": img.mode, "duration": None, "streams": []}
            for key, value in img.info.items():
                tags.append({"scope": "image", "key": key, "value": text_value(value)})
            tags.extend(image_source_types(img.info, warnings))
            for key, value in img.getexif().items():
                tags.append({"scope": "EXIF", "key": ExifTags.TAGS.get(key, str(key)), "value": text_value(value)})
            if img.getexif().get(274, 1) != 1:
                warnings.append("Image has EXIF orientation. Metadata-copy output will bake display orientation into a lossless PNG.")
    else:
        kind = "video"
        data = probe(path)
        fmt = data.get("format", {})
        actual = fmt.get("format_name", "")
        if path.suffix.lower() in {".mp4", ".mov", ".m4v"} and "mov" not in actual:
            raise ValueError("Video content does not match its MP4/MOV extension")
        if path.suffix.lower() in {".mkv", ".webm"} and "matroska" not in actual:
            raise ValueError("Video content does not match its Matroska/WebM extension")
        streams = data.get("streams", [])
        video = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
        if not video:
            raise ValueError("No playable video stream found")
        duration = float(fmt.get("duration") or 0)
        if not math.isfinite(duration) or duration <= 0 or duration > 1800:
            raise ValueError("Video duration must be known and no longer than 30 minutes")
        if video.get("width", 0) <= 0 or video.get("height", 0) <= 0:
            raise ValueError("Video dimensions must be positive")
        if video.get("width", 0) * video.get("height", 0) > 36_000_000:
            raise ValueError("Video exceeds the 36 megapixel frame limit")
        media = {"width": video.get("width"), "height": video.get("height"), "video_stream_index": video["index"], "duration": duration, "format": actual, "streams": streams, "chapters": data.get("chapters", [])}
        for scope, obj in [("format", fmt)] + [(f"stream:{s['index']}", s) for s in streams] + [(f"chapter:{i}", c) for i, c in enumerate(data.get("chapters", []))]:
            for key, value in obj.get("tags", {}).items():
                tags.append({"scope": scope, "key": key, "value": text_value(value)})
    credentials = c2pa_inspect(path)
    return {"name": display_name or path.name, "sha256": digest(path), "size_bytes": path.stat().st_size, "kind": kind, "media": media, "metadata": tags, "c2pa": credentials, "source_declarations": source_declarations(tags, credentials), "synthid": {"status": "not_tested", "detail": "Built-in inspection does not run a SynthID decoder. Configured-detector or imported results are separate hash-bound observations."}, "warnings": warnings}


def packet_hashes(path):
    return run(ffargs(path) + ["-map", "0:v?", "-map", "0:a?", "-c", "copy", "-f", "streamhash", "-hash", "sha256", "-"])


def transform(src, folder, operation, strength, before):
    kind = before["kind"]
    notes = []
    if operation == "pixel_copy":
        if kind != "image":
            raise ValueError("PNG rebuild requires a still image")
        output = folder / "output.png"
        with Image.open(src) as image:
            if image.mode not in {"RGB", "RGBA", "L", "LA", "P", "1"}:
                raise ValueError("PNG rebuild requires 8-bit RGB, palette or grayscale input")
            if image.format == "PNG":
                with src.open("rb") as stream:
                    if stream.read(25)[24] > 8:
                        raise ValueError("PNG rebuild would reduce sample precision")
            if image.mode in {"1", "L", "LA"} and image.info.get("icc_profile"):
                raise ValueError("Grayscale ICC needs a color-managed conversion before RGBA export")
            display = ImageOps.exif_transpose(image).convert("RGBA")
            display.info.clear()
            display.save(output, "PNG", icc_profile=image.info.get("icc_profile"))
        return output, {"method": "Rebuild PNG from display pixels",
                        "notes": ["Orientation normalized. RGBA pixels and available RGB ICC retained. Other metadata omitted. Pixel watermarks may persist."]}
    if operation == "metadata_copy":
        output = folder / ("output" + src.suffix.lower())
        if kind == "image":
            with Image.open(src) as img:
                oriented = img.getexif().get(274, 1) != 1
                if oriented:
                    if img.mode == "CMYK":
                        raise ValueError("Rotated CMYK images need a color-managed conversion before metadata copying")
                    output = folder / "output.png"
                    view = ImageOps.exif_transpose(img)
                    if "transparency" in view.info:
                        # PNG tRNS is stored as metadata, but its transparency is
                        # part of the displayed image. Materialize alpha before
                        # Image.frombytes intentionally discards that metadata.
                        if view.mode not in {"P", "RGB", "L"}:
                            raise ValueError("This transparent image mode needs a precision-preserving conversion before metadata copying")
                        view = view.convert("RGBA")
                    elif view.mode == "PA":
                        view = view.convert("RGBA")
                    elif view.mode not in {"RGB", "RGBA", "L", "LA", "I", "I;16"}:
                        view = view.convert("RGB")
                    clean = Image.frombytes(view.mode, view.size, view.tobytes())
                    clean.save(output, icc_profile=img.info.get("icc_profile"))
                    return output, {"method": "Orientation-normalized PNG metadata copy", "notes": ["Display orientation baked into lossless PNG; color profile retained. Palette/CMYK may be converted to RGB."]}
            return output, metadata_strip(src, output)
        if src.suffix.lower() in {".mp4", ".mov", ".m4v"}:
            return output, metadata_strip(src, output)
        command = ffargs(src) + ["-map", "0:v?", "-map", "0:a?", "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1", "-c", "copy", "-y", str(output)]
        run(command)
        return output, {"method": "Matroska/WebM stream-copy remux", "command": command, "notes": ["Video/audio retained without re-encoding. Subtitles, attachments, data streams and chapters omitted; generated muxer tags may remain."]}
    if kind == "image":
        output = folder / "output.jpg"
        quality = {"low": 95, "medium": 85, "high": 70}[strength]
        with Image.open(src) as img:
            if img.mode not in {"RGB", "RGBA", "P", "L", "LA"}:
                raise ValueError("This image mode needs a color-managed conversion before JPEG compression. Use inspection or metadata copy.")
            if img.mode in {"L", "LA"} and img.info.get("icc_profile"):
                raise ValueError("A grayscale ICC image needs a color-managed conversion before RGB JPEG compression")
            view = ImageOps.exif_transpose(img).convert("RGBA")
            clean = Image.new("RGB", view.size, "white")
            clean.paste(view, mask=view.getchannel("A"))
            clean.save(output, "JPEG", quality=quality, subsampling=0, icc_profile=img.info.get("icc_profile"))
        return output, {"method": "JPEG compression robustness test", "quality": quality, "notes": ["Lossy RGB JPEG output; transparency composited on white; orientation normalized; ICC profile retained. This is not a validated watermark removal method."]}
    streams = before["media"]["streams"]
    if any(s.get("color_transfer") in {"smpte2084", "arib-std-b67"} for s in streams):
        raise ValueError("HDR transcoding requires a color-managed workflow. Inspect or use Metadata removal copy to preserve HDR.")
    output = folder / "output.mp4"
    crf = {"low": 18, "medium": 23, "high": 28}[strength]
    command = ffargs(src) + ["-map", f"0:{before['media']['video_stream_index']}", "-map", "0:a:0?", "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-y", str(output)]
    run(command)
    return output, {"method": "H.264/AAC compression robustness test", "crf": crf, "command": command, "notes": ["Lossy re-encode of the first video/audio streams. Other streams and chapters omitted. Odd dimensions padded to even; FFmpeg may normalize rotation. This does not measure watermark removal."]}


def execute(src, folder, operation, strength, source_model, stage, *, profile="mobile_720p"):
    supported = {"verified_video", "inspect", "metadata_copy", "pixel_copy", "transcode", "social_transcode", "strip_social_transcode"}
    if operation not in supported:
        raise ValueError("Unsupported processing operation")
    distribution = operation in {"social_transcode", "strip_social_transcode"}
    if distribution:
        from .processing import PROFILES
        if profile not in PROFILES:
            raise ValueError("Unknown processing profile")
    src, folder = Path(src), Path(folder)
    stage("Inspecting original")
    before = scan(src, source_model.get("filename"))
    packages = {}
    for name in ("Pillow", "fastapi", "c2pa-python"):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = "unavailable"
    report = {"schema_version": "2.2", "created_at": utcnow(), "source_model": source_model.get("model", ""), "source_model_evidence": "User declaration; not independently verified", "operation": operation, "parameters": {"strength": strength if operation == "transcode" else None}, "before": before, "after": None, "verification": {}, "transform": None, "limitations": LIMITATIONS, "observations": [], "environment": {"python": sys.version, "packages": packages}}
    if distribution:
        report["parameters"]["profile"] = profile
    if before["kind"] == "video":
        for tool in ("ffmpeg", "ffprobe"):
            try:
                report["environment"][tool] = run([executable(tool), "-version"], 10).splitlines()[0]
            except ValueError as exc:
                report["environment"][tool] = str(exc)
    output = None
    if operation == "verified_video":
        from .lossless import clean
        output, report["after"], report["transform"], report["verification"] = clean(src, folder, before, stage)
        report["quality"] = {"status": "verified_identical", "scope": report["verification"]["scope"],
                             "watermark_conclusion": "none"}
    elif operation != "inspect":
        stage("Creating research copy")
        if distribution:
            from .processing import run_pipeline
            output, report["pipeline"] = run_pipeline(src, folder, before, profile, operation == "strip_social_transcode", stage)
            report["transform"] = {"method": "Local two-stage distribution simulation", "profile_id": profile,
                                   "strip_first": operation == "strip_social_transcode", "notes": report["pipeline"]["limitations"]}
        else:
            output, report["transform"] = transform(src, folder, operation, strength, before)
        stage("Verifying output and rescanning")
        report["after"] = report["pipeline"]["stages"][-1]["inspection"] if distribution else scan(output)
        if before["kind"] == "image":
            a, b = image_pixels(src), image_pixels(output)
            report["verification"] = {"decoded": True, "pixel_identical": a == b, "original_display_pixels": a, "output_display_pixels": b, "scope": "RGBA samples after EXIF orientation; not color-managed visual equivalence"}
            if operation in {"metadata_copy", "pixel_copy"} and a != b:
                raise ValueError("Research copy changed decoded image samples; output rejected")
        elif distribution:
            report["verification"] = dict(report["pipeline"]["stages"][-1]["verification"])
            report["verification"]["duration_delta_seconds"] = report["after"]["media"]["duration"] - before["media"]["duration"]
            report["verification"]["duration_delta_scope"] = "Original to final delivery; inspect each stage for its checked duration delta"
            report["verification"]["per_stage_duration_tolerance_seconds"] = report["verification"].pop("duration_tolerance_seconds")
            report["verification"]["duration_tolerance_scope"] = "Each encoding stage, not the aggregate original-to-delivery delta"
            report["verification"]["all_pipeline_stages_verified"] = True
        else:
            run(ffargs(output)[:4] + ["-xerror"] + ffargs(output)[4:] + ["-map", "0:v?", "-map", "0:a?", "-f", "null", "-"])
            verification = {"decoded": True, "duration_delta_seconds": report["after"]["media"]["duration"] - before["media"]["duration"]}
            if operation == "metadata_copy":
                a, b = packet_hashes(src), packet_hashes(output)
                verification.update({"packet_hashes_identical": a == b, "original_packet_hashes": a, "output_packet_hashes": b})
                if a != b:
                    raise ValueError("Metadata-only output changed encoded video/audio packet hashes; output rejected")
            report["verification"] = verification
        report["verification"]["original_unchanged"] = digest(src) == before["sha256"]
        if not report["verification"]["original_unchanged"]:
            raise ValueError("Original hash changed during processing")
        stage("Measuring output quality")
        report["quality"] = measure_quality(src, output, before["kind"], before["media"], report["after"]["media"])
    else:
        report["verification"] = {"scope": "Image decoded; video inspection reads headers only. Processing jobs fully decode their output."}
        if before["kind"] == "image":
            report["verification"]["decoded"] = True
        report["quality"] = {"status": "not_applicable", "scope": "No derivative was created"}
    report["assessments"] = assess(before, report["after"], report["verification"])
    return report, output
