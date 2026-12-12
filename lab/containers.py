"""Conservative, streaming metadata removal for research copies.

Only recognized container locations are changed. This does not inspect or remove
pixel/audio watermarks and is not proof that all provenance has been removed.
Source bytes are never modified; a failed operation never publishes a partial copy.
"""
from __future__ import annotations

import os
import struct
import tempfile
import zlib
from pathlib import Path
from typing import BinaryIO

# C2PA ContentProvenanceBox extended_type, C2PA specification 2.4, BMFF section.
# https://spec.c2pa.org/specifications/specifications/2.4/specs/C2PA_Specification.html
C2PA_UUID = bytes.fromhex("d8fec3d61b0e483c92975828877ec481")
# Adobe XMP Toolkit, ISOBaseMedia_Support.hpp k_xmpUUID (see docs/REFERENCES.md).
XMP_UUID = bytes.fromhex("be7acfcb97a942e89c71999491e3afac")
COPY_SIZE = 1024 * 1024
MAX_RECORDS = 100_000
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_METADATA = {b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"caBX"}
WEBP_METADATA = {b"EXIF", b"XMP ", b"C2PA"}


def _read(source: BinaryIO, size: int) -> bytes:
    value = source.read(size)
    if len(value) != size:
        raise ValueError("Truncated container data")
    return value


def _copy(source: BinaryIO, target: BinaryIO, size: int) -> None:
    while size:
        part = _read(source, min(size, COPY_SIZE))
        target.write(part)
        size -= len(part)


def _zeros(target: BinaryIO, size: int) -> None:
    block = b"\0" * min(size, COPY_SIZE)
    while size:
        count = min(size, len(block))
        target.write(block[:count])
        size -= count


def _removed(report: dict, kind: str, count: int, offset: int) -> None:
    report["removed"].append({"type": kind, "offset": offset, "bytes": count})
    report["removed_count"] += 1
    report["removed_bytes"] += count


def _png(source: BinaryIO, target: BinaryIO, report: dict) -> None:
    if _read(source, 8) != PNG_SIGNATURE:
        raise ValueError("Not a PNG file")
    target.write(PNG_SIGNATURE)
    seen_header = seen_data = ended_data = False
    for _ in range(MAX_RECORDS):
        offset = source.tell()
        header = _read(source, 8)
        size, kind = struct.unpack(">I4s", header)
        if size > 0x7FFFFFFF or not all(65 <= c <= 90 or 97 <= c <= 122 for c in kind) or kind[2] & 32:
            raise ValueError("Invalid PNG chunk header")
        if not seen_header and kind != b"IHDR":
            raise ValueError("PNG must start with IHDR")
        if kind == b"IHDR":
            if seen_header or size != 13:
                raise ValueError("Invalid or duplicate PNG IHDR")
            seen_header = True
        if kind == b"IDAT":
            if ended_data:
                raise ValueError("PNG IDAT chunks must be consecutive")
            seen_data = True
        elif seen_data:
            ended_data = True
        if kind == b"IEND" and (size != 0 or not seen_data):
            raise ValueError("Invalid PNG IEND or missing IDAT")
        drop = kind in PNG_METADATA
        if not drop:
            target.write(header)
        crc = zlib.crc32(kind)
        remaining = size
        while remaining:
            part = _read(source, min(remaining, COPY_SIZE))
            if kind == b"IHDR":
                width, height = struct.unpack(">II", part[:8])
                if not width or not height:
                    raise ValueError("PNG dimensions must be positive")
            crc = zlib.crc32(part, crc)
            if not drop:
                target.write(part)
            remaining -= len(part)
        stored_crc = _read(source, 4)
        if crc & 0xFFFFFFFF != struct.unpack(">I", stored_crc)[0]:
            raise ValueError(f"PNG CRC mismatch in {kind.decode('ascii')}")
        if not drop:
            target.write(stored_crc)
        else:
            _removed(report, kind.decode("ascii"), size + 12, offset)
        if kind == b"IEND":
            if source.read(1):
                raise ValueError("Unexpected data after PNG IEND")
            return
    raise ValueError("PNG chunk count exceeds resource limit")


def _jpeg_entropy(source: BinaryIO, target: BinaryIO) -> None:
    """Copy scan bytes until an unstuffed marker; leave it for the segment parser."""
    while True:
        start = source.tell()
        data = source.read(COPY_SIZE)
        if not data:
            raise ValueError("JPEG scan is missing an end marker")
        cursor = 0
        while True:
            marker = data.find(b"\xff", cursor)
            if marker < 0:
                target.write(data)
                break
            after = marker + 1
            while after < len(data) and data[after] == 0xFF:
                after += 1
            if after == len(data):
                # Preserve fill bytes, keeping the final FF for the next read.
                target.write(data[:-1])
                source.seek(start + len(data) - 1)
                if len(data) == 1:
                    raise ValueError("Truncated JPEG marker")
                break
            if data[after] == 0 or 0xD0 <= data[after] <= 0xD7:
                cursor = after + 1
                continue
            target.write(data[:marker])
            source.seek(start + marker)
            return


def _jpeg(source: BinaryIO, target: BinaryIO, report: dict) -> None:
    if _read(source, 2) != b"\xff\xd8":
        raise ValueError("Not a JPEG file")
    target.write(b"\xff\xd8")
    seen_frame = seen_scan = False
    drop_markers = {0xE1, 0xEB, 0xED, 0xFE}
    for _ in range(MAX_RECORDS):
        offset = source.tell()
        if _read(source, 1) != b"\xff":
            raise ValueError("Invalid JPEG marker")
        fill_count = 1
        marker = _read(source, 1)[0]
        while marker == 0xFF:
            fill_count += 1
            if fill_count > COPY_SIZE:
                raise ValueError("Excessive JPEG marker fill")
            marker = _read(source, 1)[0]
        prefix = b"\xff" * fill_count + bytes([marker])
        if marker == 0xD9:
            if not seen_frame or not seen_scan:
                raise ValueError("JPEG is missing frame or scan data")
            target.write(prefix)
            if source.read(1):
                raise ValueError("Trailing or concatenated JPEG data is unsupported")
            return
        if marker in {0, 0xD8} or 0xD0 <= marker <= 0xD7:
            raise ValueError("Unexpected JPEG standalone marker")
        if marker == 1:  # TEM, standalone
            target.write(prefix)
            continue
        length_bytes = _read(source, 2)
        size = struct.unpack(">H", length_bytes)[0]
        if size < 2:
            raise ValueError("Invalid JPEG segment length")
        payload = _read(source, size - 2)
        if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
            if len(payload) < 6:
                raise ValueError("Truncated JPEG frame header")
            seen_frame = True
        if marker in drop_markers:
            name = "COM" if marker == 0xFE else f"APP{marker - 0xE0}"
            _removed(report, name, len(prefix) + size, offset)
        else:
            target.write(prefix + length_bytes + payload)
        if marker == 0xDA:
            if not seen_frame or len(payload) < 4:
                raise ValueError("Invalid JPEG scan header")
            seen_scan = True
            _jpeg_entropy(source, target)
    raise ValueError("JPEG segment count exceeds resource limit")


def _webp(source: BinaryIO, target: BinaryIO, report: dict) -> None:
    header = _read(source, 12)
    if header[:4] != b"RIFF" or header[8:] != b"WEBP":
        raise ValueError("Not a WebP file")
    end = struct.unpack("<I", header[4:8])[0] + 8
    source.seek(0, os.SEEK_END)
    if end != source.tell() or end < 12 or end % 2:
        raise ValueError("WebP RIFF size does not match file size")
    source.seek(12)
    target.write(header)
    seen_extended = seen_image = seen_animation = False
    for index in range(MAX_RECORDS):
        if source.tell() == end:
            if not seen_image:
                raise ValueError("WebP has no image bitstream")
            output_end = target.tell()
            target.seek(4)
            target.write(struct.pack("<I", output_end - 8))
            target.seek(output_end)
            return
        offset = source.tell()
        if end - offset < 8:
            raise ValueError("Truncated WebP chunk header")
        chunk_header = _read(source, 8)
        kind, size = struct.unpack("<4sI", chunk_header)
        if source.tell() + size + (size & 1) > end:
            raise ValueError("WebP chunk exceeds RIFF bounds")
        if kind == b"VP8X":
            if index != 0 or seen_extended or size != 10:
                raise ValueError("Invalid WebP VP8X header")
            seen_extended = True
            payload = bytearray(_read(source, size))
            payload[0] &= ~0x0C  # Clear EXIF and XMP, preserve ICC/alpha/animation.
            target.write(chunk_header + payload)
        elif kind in WEBP_METADATA:
            source.seek(size, os.SEEK_CUR)
            _removed(report, kind.decode("ascii"), 8 + size + (size & 1), offset)
        else:
            target.write(chunk_header)
            _copy(source, target, size)
        if size & 1:
            pad = _read(source, 1)
            if pad != b"\0":
                raise ValueError("Nonzero WebP chunk padding")
            if kind not in WEBP_METADATA:
                target.write(pad)
        if kind in {b"VP8 ", b"VP8L", b"ANMF"}:
            seen_image = True
        if kind in {b"ANIM", b"ANMF"}:
            seen_animation = True
            if not seen_extended:
                raise ValueError("WebP animation requires VP8X")
    raise ValueError("WebP chunk count exceeds resource limit")


def _bmff(source: BinaryIO, target: BinaryIO, report: dict) -> None:
    source.seek(0, os.SEEK_END)
    file_end = source.tell()
    source.seek(0)
    changes: list[tuple[int, int, int, str]] = []
    count = 0
    top_types: set[bytes] = set()
    # Only descend known container headers; sample descriptions and media are opaque.
    containers = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"moof", b"traf", b"mfra"}
    metadata_parents = {(), (b"moov",)}

    def walk(start: int, end: int, path: tuple[bytes, ...]) -> None:
        nonlocal count
        if len(path) > 16:
            raise ValueError("BMFF nesting exceeds resource limit")
        cursor = start
        while cursor < end:
            count += 1
            if count > MAX_RECORDS:
                raise ValueError("BMFF box count exceeds resource limit")
            if end - cursor < 8:
                raise ValueError("Truncated BMFF box header")
            source.seek(cursor)
            size32, kind = struct.unpack(">I4s", _read(source, 8))
            header_size = 8
            if size32 == 1:
                if end - cursor < 16:
                    raise ValueError("Truncated BMFF extended box header")
                size = struct.unpack(">Q", _read(source, 8))[0]
                header_size = 16
            elif size32 == 0:
                size = end - cursor
            else:
                size = size32
            if size < header_size or size > end - cursor:
                raise ValueError("BMFF box size exceeds container bounds")
            box_uuid = None
            if kind == b"uuid":
                if size < header_size + 16:
                    raise ValueError("Truncated BMFF UUID box")
                box_uuid = _read(source, 16)
            if not path:
                top_types.add(kind)
                if kind == b"ftyp":
                    if size < header_size + 8 or (size - header_size) % 4:
                        raise ValueError("Invalid BMFF file type box")
                    major = _read(source, 4)
                    if major in {b"avif", b"avis", b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"}:
                        raise ValueError("HEIF/AVIF containers require a separate image-aware editor")
            parent_allows = path in metadata_parents or (path and path[-1] in {b"trak", b"mdia"})
            drop = box_uuid == C2PA_UUID or (not path and box_uuid == XMP_UUID) or (kind in {b"udta", b"meta", b"XMP_", b"xml "} and parent_allows)
            if drop:
                label = "uuid:XMP" if box_uuid == XMP_UUID else kind.decode("latin1")
                changes.append((cursor, size, size32, label))
            elif kind in containers:
                walk(cursor + header_size, cursor + size, path + (kind,))
            cursor += size

    walk(0, file_end, ())
    if b"moov" not in top_types:
        raise ValueError("BMFF video has no movie box")
    cursor = 0
    source.seek(0)
    for offset, size, size32, kind in sorted(changes):
        _copy(source, target, offset - cursor)
        if size32 == 1:
            target.write(struct.pack(">I4sQ", 1, b"free", size))
            used = 16
        else:
            target.write(struct.pack(">I4s", 0 if size32 == 0 else size, b"free"))
            used = 8
        _zeros(target, size - used)
        source.seek(offset + size)
        cursor = offset + size
        _removed(report, kind, size - used, offset)
    _copy(source, target, file_end - cursor)
    report["scanned_boxes"] = count


def metadata_strip(src: Path, dst: Path) -> dict:
    """Create a metadata-reduced copy; raise ValueError on malformed containers.

    JPEG/PNG/WebP compressed image data remains byte-identical. BMFF replacements
    preserve every box length and media offset. Unknown/private metadata, codec
    headers, and external provenance may remain. No source sidecars are touched.
    """
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve() or (dst.exists() and os.path.samefile(src, dst)):
        raise ValueError("Source and output must be different files")
    if dst.is_symlink() or dst.exists():
        raise ValueError("Output already exists; choose a fresh output path")
    suffix = src.suffix.lower()
    if suffix in {".jpg", ".jpeg"}:
        fn, method = _jpeg, "JPEG segment copy"
        notes = ["Removed APP1, APP11, APP13 and COM segments. APP0, APP2 (including ICC), APP14 and image scans retained.",
                 "EXIF orientation is removed; viewers may display a formerly rotated image differently. Compressed pixels are unchanged."]
    elif suffix == ".png":
        fn, method = _png, "PNG chunk copy with CRC validation"
        notes = ["Removed tEXt, zTXt, iTXt, eXIf and caBX; image, animation and color-management chunks retained."]
    elif suffix == ".webp":
        fn, method = _webp, "WebP RIFF chunk copy"
        notes = ["Removed EXIF, XMP and C2PA chunks; ICC, image and animation chunks retained. VP8X metadata flags and RIFF size updated."]
    elif suffix in {".mp4", ".mov", ".m4v"}:
        fn, method = _bmff, "BMFF metadata box neutralization"
        notes = ["Recognized C2PA UUID, top-level Adobe XMP UUID and metadata boxes at supported movie/track locations replaced by same-length free boxes; media bytes and offsets retained.",
                 "Removing user metadata can remove chapters or alter metadata-dependent presentation. Codec/sample-entry metadata and unknown private boxes are retained."]
    else:
        raise ValueError("Unsupported format for structural metadata removal")
    report = {"method": method, "removed_count": 0, "removed_bytes": 0, "removed": [], "notes": notes + [
        "This changes container metadata only. It does not remove SynthID or prove absence of provenance. Source files and sidecars are untouched."]}
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix=".metadata-", suffix=".tmp", dir=dst.parent)
    try:
        with src.open("rb") as source, os.fdopen(fd, "w+b") as target:
            before = os.fstat(source.fileno())
            fn(source, target, report)
            after = os.fstat(source.fileno())
            if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
                raise ValueError("Source changed during processing")
            report["input_bytes"] = before.st_size
            target.flush()
            os.fsync(target.fileno())
            report["output_bytes"] = target.seek(0, os.SEEK_END)
        if dst.exists():
            raise ValueError("Output path appeared during processing")
        # Windows rename refuses replacement; fresh job paths are the public API contract.
        os.rename(staging, dst)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        Path(staging).unlink(missing_ok=True)
        raise
    return report
