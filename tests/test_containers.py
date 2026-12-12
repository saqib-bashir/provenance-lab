"""Synthetic container regressions; these do not need a watermark service."""
import struct
import shutil
import unittest
import uuid
import zlib
from pathlib import Path

from lab.containers import C2PA_UUID, PNG_SIGNATURE, metadata_strip


def box(kind, payload=b"", extended=False):
    return (struct.pack(">I4sQ", 1, kind, len(payload) + 16) if extended else
            struct.pack(">I4s", len(payload) + 8, kind)) + payload


def png_chunk(kind, payload=b""):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def riff_chunk(kind, payload=b""):
    return kind + struct.pack("<I", len(payload)) + payload + (b"\0" if len(payload) & 1 else b"")


def webp(*chunks):
    payload = b"WEBP" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(payload)) + payload


def jpeg_segment(marker, payload):
    return b"\xff" + bytes([marker]) + struct.pack(">H", len(payload) + 2) + payload


class MetadataContainerTests(unittest.TestCase):
    def setUp(self):
        # Normal inherited ACLs work in Windows sandboxed runners; Python 3.13's
        # private TemporaryDirectory ACL can exclude the sandbox identity.
        self.test_root = (Path.cwd() / ".test-tmp").resolve()
        self.root = self.test_root / uuid.uuid4().hex
        self.root.mkdir(parents=True)

    def tearDown(self):
        if self.root.resolve().is_relative_to(self.test_root):
            shutil.rmtree(self.root)
        if self.test_root.exists() and not any(self.test_root.iterdir()):
            self.test_root.rmdir()

    def strip(self, data, suffix):
        src = self.root / ("original" + suffix)
        dst = self.root / ("copy" + suffix)
        src.write_bytes(data)
        report = metadata_strip(src, dst)
        self.assertEqual(src.read_bytes(), data, "Source evidence must be unchanged")
        return dst.read_bytes(), report

    def rejects(self, data, suffix):
        src = self.root / ("bad" + suffix)
        dst = self.root / ("output" + suffix)
        src.write_bytes(data)
        with self.assertRaises(ValueError):
            metadata_strip(src, dst)
        self.assertFalse(dst.exists(), "Failed processing must not publish an output")
        self.assertEqual(src.read_bytes(), data)
        self.assertFalse(list(self.root.glob(".metadata-*")))

    def test_bmff_does_not_classify_media_or_ancestors_by_keywords(self):
        # Regression for the original tool erasing entire moov and mdat boxes.
        leaf = box(b"free", b"c2pa TikTok Seedance arbitrary non-metadata bytes")
        moov = box(b"moov", box(b"trak", leaf))
        mdat = box(b"mdat", b"c2pa SynthID capcut " * 20)
        original = box(b"ftyp", b"isom\0\0\0\0isom") + moov + mdat
        output, report = self.strip(original, ".mp4")
        self.assertEqual(output, original)
        self.assertEqual(report["removed_count"], 0)

    def test_bmff_uuid_metadata_and_offsets_are_preserved(self):
        prefix = box(b"ftyp", b"isom\0\0\0\0isom")
        udta = box(b"udta", box(b"name", b"metadata"))
        moov = box(b"moov", box(b"trak", box(b"mdia", box(b"free"))) + udta)
        recognized = box(b"uuid", C2PA_UUID + b"credential", extended=True)
        unrelated = box(b"uuid", b"\x01" * 16 + b"c2pa")
        mdat = box(b"mdat", b"encoded sample payload")
        original = prefix + moov + recognized + unrelated + mdat
        output, report = self.strip(original, ".mov")
        self.assertEqual(len(output), len(original))
        self.assertEqual(output.find(mdat), original.find(mdat))
        self.assertIn(unrelated, output)
        self.assertNotIn(b"credential", output)
        self.assertNotIn(b"metadata", output)
        self.assertEqual(report["removed_count"], 2)
        offset = len(prefix) + len(moov)
        self.assertEqual(struct.unpack(">I4sQ", output[offset:offset+16]), (1, b"free", len(recognized)))
        self.assertEqual(output[len(prefix)+4:len(prefix)+8], b"moov")

    def test_adobe_xmp_uuid_changes_only_at_root(self):
        uid = bytes.fromhex("be7acfcb97a942e89c71999491e3afac")
        nested = box(b"moov", box(b"uuid", uid + b"nested"))
        media = box(b"mdat", uid + b"unaltered")
        root = box(b"uuid", uid + b"top-level packet", extended=True)
        output, details = self.strip(nested + root + media, ".mp4")
        self.assertTrue(output.startswith(nested))
        self.assertEqual(output[len(nested) + len(root):], media)
        self.assertNotIn(b"top-level packet", output)
        self.assertEqual([v["type"] for v in details["removed"]], ["uuid:XMP"])

    def test_bmff_zero_size_metadata_at_eof(self):
        original = box(b"moov") + struct.pack(">I4s", 0, b"uuid") + C2PA_UUID + b"test"
        output, report = self.strip(original, ".m4v")
        self.assertEqual(len(output), len(original))
        self.assertEqual(output[8:16], struct.pack(">I4s", 0, b"free"))
        self.assertEqual(report["removed_count"], 1)

    def test_bmff_rejects_bad_bounds_and_short_uuid(self):
        cases = [box(b"moov") + b"bad", box(b"moov", struct.pack(">I4s", 999, b"trak")),
                 box(b"moov") + box(b"uuid", b"short"), struct.pack(">I4sQ", 1, b"moov", 8)]
        for data in cases:
            with self.subTest(data=data):
                self.rejects(data, ".mp4")

    def test_png_strips_metadata_and_preserves_image_color(self):
        header = png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
        gamma = png_chunk(b"gAMA", struct.pack(">I", 45455))
        pixels = png_chunk(b"IDAT", zlib.compress(b"\0\x7f"))
        ending = png_chunk(b"IEND")
        original = PNG_SIGNATURE + header + gamma + png_chunk(b"iTXt", b"provenance") + png_chunk(b"caBX", b"credential") + pixels + ending
        output, report = self.strip(original, ".png")
        self.assertEqual(output, PNG_SIGNATURE + header + gamma + pixels + ending)
        self.assertEqual(report["removed_count"], 2)

    def test_png_rejects_crc_even_on_removed_metadata(self):
        header = png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
        corrupt = bytearray(png_chunk(b"tEXt", b"prompt\0example"))
        corrupt[-1] ^= 1
        self.rejects(PNG_SIGNATURE + header + corrupt, ".png")

    def test_png_rejects_truncation_and_trailer(self):
        self.rejects(PNG_SIGNATURE + b"\0\0", ".png")
        data = PNG_SIGNATURE + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)) + png_chunk(b"IDAT", b"data") + png_chunk(b"IEND")
        self.rejects(data + b"extra", ".png")

    def test_webp_metadata_flags_and_icc_are_preserved(self):
        vp8x = riff_chunk(b"VP8X", bytes([0x3C]) + b"\0" * 9)
        icc = riff_chunk(b"ICCP", b"profile")
        pixels = riff_chunk(b"VP8L", b"compressed pixels")
        original = webp(vp8x, icc, pixels, riff_chunk(b"EXIF", b"exif"), riff_chunk(b"XMP ", b"xmp"), riff_chunk(b"C2PA", b"manifest"))
        output, report = self.strip(original, ".webp")
        expected_vp8x = riff_chunk(b"VP8X", bytes([0x30]) + b"\0" * 9)
        self.assertEqual(output, webp(expected_vp8x, icc, pixels))
        self.assertEqual(report["removed_count"], 3)

    def test_webp_animation_chunks_preserved(self):
        vp8x = riff_chunk(b"VP8X", bytes([0x02]) + b"\0" * 9)
        anim = riff_chunk(b"ANIM", b"\0" * 6)
        frame = riff_chunk(b"ANMF", b"\0" * 16 + riff_chunk(b"VP8L", b"frame"))
        original = webp(vp8x, anim, frame, riff_chunk(b"C2PA", b"test"))
        output, _ = self.strip(original, ".webp")
        self.assertEqual(output, webp(vp8x, anim, frame))

    def test_webp_rejects_bad_riff_size_and_padding(self):
        good = webp(riff_chunk(b"VP8L", b"a"))
        self.rejects(good[:-1], ".webp")
        self.rejects(good[:-1] + b"x", ".webp")

    def test_jpeg_preserves_scan_icc_app0_and_app14(self):
        app0 = jpeg_segment(0xE0, b"JFIF\0")
        icc = jpeg_segment(0xE2, b"ICC_PROFILE\0test")
        adobe = jpeg_segment(0xEE, b"Adobe")
        frame = jpeg_segment(0xC0, b"\x08\0\x01\0\x01\x01\x01\x11\0")
        scan = jpeg_segment(0xDA, b"\x01\x01\0\0\x3f\0")
        entropy = b"encoded\xff\0stuffed\xff\xd0restart"
        # Metadata between progressive scans must be visited, not blindly copied.
        original = b"\xff\xd8" + app0 + jpeg_segment(0xE1, b"Exif\0metadata") + icc + adobe + frame + scan + entropy + jpeg_segment(0xEB, b"jumbf") + scan + b"pixels" + b"\xff\xd9"
        output, report = self.strip(original, ".jpg")
        expected = b"\xff\xd8" + app0 + icc + adobe + frame + scan + entropy + scan + b"pixels" + b"\xff\xd9"
        self.assertEqual(output, expected)
        self.assertEqual(report["removed_count"], 2)

    def test_jpeg_rejects_truncated_segment_and_missing_scan(self):
        self.rejects(b"\xff\xd8\xff\xe1\0\x10short", ".jpg")
        self.rejects(b"\xff\xd8\xff\xd9", ".jpg")

    def test_refuses_input_overwrite_or_existing_output(self):
        src = self.root / "source.png"
        src.write_bytes(b"evidence")
        with self.assertRaises(ValueError):
            metadata_strip(src, src)
        dst = self.root / "existing.png"
        dst.write_bytes(b"other evidence")
        with self.assertRaises(ValueError):
            metadata_strip(src, dst)
        self.assertEqual(src.read_bytes(), b"evidence")
        self.assertEqual(dst.read_bytes(), b"other evidence")


if __name__ == "__main__":
    unittest.main()
