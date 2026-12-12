"""Stream-copy video into a fresh container and verify every decoded A/V stream."""
from __future__ import annotations

from fractions import Fraction
import hashlib
from pathlib import Path
import re
import tempfile

MAX_LEDGER = 256 * 1024 * 1024
MAX_STREAMS = 16
VIDEO_FIELDS = ("width", "height", "pix_fmt", "sample_aspect_ratio", "color_space",
                "color_primaries", "color_range", "color_transfer", "chroma_location", "field_order")
AUDIO_FIELDS = ("sample_rate", "channels", "channel_layout", "sample_fmt")


def selected(media):
    streams = [s for s in media["streams"] if s.get("codec_type") in {"video", "audio"}
               and not s.get("disposition", {}).get("attached_pic")]
    if not any(s["codec_type"] == "video" for s in streams) or len(streams) > MAX_STREAMS:
        raise ValueError("Verified cleanup needs a playable video and at most 16 video/audio tracks")
    for stream in streams:
        if stream["codec_type"] == "video":
            pixels = int(stream.get("width", 0)) * int(stream.get("height", 0))
            if not 0 < pixels <= 36_000_000:
                raise ValueError("Video track outside verification dimensions")
    return streams


def presentation(stream):
    fields = VIDEO_FIELDS if stream["codec_type"] == "video" else AUDIO_FIELDS
    details = {key: stream.get(key) for key in ("codec_type", "codec_name", *fields)}
    details["display"] = [s for s in stream.get("side_data_list", [])
                          if s.get("side_data_type") in {"Display Matrix", "Mastering display metadata",
                                                         "Content light level metadata", "DOVI configuration record"}]
    details["default"] = stream.get("disposition", {}).get("default", 0)
    return details


def summarize(lines, streams):
    """Reduce FFmpeg framehash v2 output by track, ignoring interleaving."""
    bases = {}
    counts = [0] * len(streams)
    payloads = [hashlib.sha256() for _ in streams]
    timing = [hashlib.sha256() for _ in streams]
    for line in lines:
        if line.startswith("#tb "):
            idx, base = line[4:].split(":", 1)
            bases[int(idx)] = Fraction(base.strip())
            continue
        if line.startswith("#") or not line.strip():
            continue
        fields = [value.strip() for value in line.split(",")]
        if len(fields) < 6 or not re.fullmatch("[a-fA-F0-9]{64}", fields[5]):
            raise ValueError("Invalid FFmpeg frame hash")
        idx, pts, duration, size = map(int, (fields[0], fields[2], fields[3], fields[4]))
        if idx not in bases or not 0 <= idx < len(streams) or size <= 0 or bases[idx] <= 0:
            raise ValueError("Invalid track in decoded frame ledger")
        counts[idx] += 1
        payloads[idx].update(f"{size}:{fields[5]}\n".encode("ascii"))
        timing[idx].update(f"{pts * bases[idx]}:{duration * bases[idx]}\n".encode("ascii"))
    if not counts or not all(counts):
        raise ValueError("A selected stream yielded no decoded frames or samples")
    return [{"type": s["codec_type"], "frames_or_blocks": counts[i],
             "decoded_sha256": payloads[i].hexdigest(), "timing_sha256": timing[i].hexdigest()}
            for i, s in enumerate(streams)]


def encoded_digests(text, streams):
    """Read legacy streamhash rows and the FFmpeg 9 checksum table."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    table = "#hash: SHA256" in lines
    hashes = []
    for line in lines:
        if line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split(",")]
        idx = len(hashes)
        if len(parts) < 3 or idx >= len(streams) or parts[0] != str(idx):
            raise ValueError("Invalid encoded stream index or layout")
        if table:
            if not parts[1].isdigit() or int(parts[1]) <= 0:
                raise ValueError("Invalid encoded stream size")
            digest = parts[2]
        else:
            if parts[1] != streams[idx]["codec_type"][0] or not parts[2].startswith("SHA256="):
                raise ValueError("Invalid encoded stream type or hash algorithm")
            digest = parts[2][7:]
        if not re.fullmatch("[0-9a-fA-F]{64}", digest):
            raise ValueError("Invalid encoded SHA-256")
        hashes.append(digest.lower())
    if len(hashes) != len(streams):
        raise ValueError("Missing encoded stream hash")
    return hashes


def inspect_streams(path, streams, scratch):
    from .engine import ffargs, run
    inputs = ffargs(path)
    maps = [arg for stream in streams for arg in ("-map", "0:" + str(stream["index"]))]
    encoded = run(inputs + maps + ["-c", "copy", "-f", "streamhash", "-hash", "sha256", "-"])
    packets = encoded_digests(encoded, streams)
    ledger = scratch / "frames.sha256"
    command = inputs[:4] + ["-xerror", "-copyts", "-noautorotate"] + inputs[4:] + maps
    command += ["-c:v", "rawvideo", "-threads:v", "1", "-fps_mode:v", "passthrough",
                "-enc_time_base:v", "demux", "-c:a", "pcm_f64le", "-f", "framehash",
                "-hash", "sha256", "-fs", str(MAX_LEDGER), "-y", str(ledger)]
    run(command)
    if ledger.stat().st_size >= MAX_LEDGER:
        raise ValueError("Full verification exceeded the 256 MiB frame ledger limit")
    with ledger.open(encoding="utf8") as reader:
        records = summarize(reader, streams)
    for row, digest in zip(records, packets):
        row["encoded_sha256"] = digest
    return records


def clean(source, folder, before, stage):
    from .engine import digest, ffargs, run, scan
    if before["kind"] != "video":
        raise ValueError("Verified video cleanup requires a video")
    streams = selected(before["media"])
    suffix = source.suffix.lower()
    output = folder / ("output" + suffix)
    if output.exists() or output.is_symlink():
        raise ValueError("Output path already exists")
    with tempfile.TemporaryDirectory(dir=folder, prefix="verify-") as tmp:
        scratch = Path(tmp)
        candidate = scratch / output.name
        command = ffargs(source) + ["-copyts"]
        for stream in streams:
            command.extend(["-map", "0:" + str(stream["index"])])
        command += ["-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
                    "-c", "copy", "-fflags", "+bitexact"]
        if suffix in {".mp4", ".mov", ".m4v"}:
            command += ["-movflags", "+faststart", "-write_tmcd", "0", "-f",
                        "mov" if suffix == ".mov" else "mp4"]
        command += ["-n", str(candidate)]
        stage("Rebuilding container without re-encoding")
        run(command)
        after = scan(candidate)
        copied = selected(after["media"])
        if list(map(presentation, streams)) != list(map(presentation, copied)):
            raise ValueError("Track layout, color, audio or display parameters changed. Copy rejected.")
        stage("Hashing all original video frames and audio blocks")
        original = inspect_streams(source, streams, scratch)
        stage("Checking every copied frame, audio block and timestamp")
        result = inspect_streams(candidate, copied, scratch)
        if original != result:
            raise ValueError("Encoded data, decoded media or timing differed. No output released.")
        if digest(source) != before["sha256"] or digest(candidate) != after["sha256"]:
            raise ValueError("Media changed during verification")
        if after["c2pa"]["status"] == "present" or after.get("source_declarations"):
            raise ValueError("The rebuilt file still contains an embedded credential or source declaration")
        omitted = [{"index": s["index"], "type": s.get("codec_type")} for s in before["media"]["streams"]
                   if s not in streams]
        transform = {"method": "Verified video cleanup", "command": command, "omitted_streams": omitted,
                     "omitted_chapters": len(before["media"].get("chapters", [])),
                     "notes": ["New container with playable video and audio copied intact. Chapters, cover art, subtitles and data tracks omitted.",
                               "Generated container fields, codec data and any in-signal marks can remain. Check credential status independently."]}
        verification = {"decoded": True, "packet_hashes_identical": True, "decoded_hashes_identical": True,
                        "timing_identical": True, "presentation_fields_identical": True, "original_unchanged": True,
                        "original_tracks": original, "output_tracks": result,
                        "duration_delta_seconds": after["media"]["duration"] - before["media"]["duration"],
                        "scope": "All mapped tracks. Encoded payloads, decoded raw video, PCM float64 audio, presentation timestamps and block durations compared via FFmpeg."}
        candidate.rename(output)
    return output, after, transform, verification
