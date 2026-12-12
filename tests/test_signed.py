"""Real C2PA manifests signed using ephemeral, untrusted test certificates."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import subprocess

import c2pa
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from PIL import Image
import pytest

from lab.engine import execute


def signer_info():
    now = datetime.now(timezone.utc)
    root_key = ec.generate_private_key(ec.SECP256R1())
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Provenance Lab ephemeral TEST root")])
    root = (x509.CertificateBuilder().subject_name(root_name).issuer_name(root_name)
            .public_key(root_key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=2))
            .add_extension(x509.BasicConstraints(ca=True, path_length=1), critical=True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(root_key.public_key()), critical=False)
            .sign(root_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Ephemeral TEST signer - not a trusted identity")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(root_name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), critical=False)
            .sign(root_key, hashes.SHA256()))
    chain = cert.public_bytes(serialization.Encoding.PEM) + root.public_bytes(serialization.Encoding.PEM)
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    info = c2pa.C2paSignerInfo("es256", chain, private, b"")
    info.ta_url = None  # Native null disables timestamping; an empty URL is not null.
    return info


@pytest.mark.parametrize("extension", [".jpg", ".png", ".webp", ".mp4"])
def test_real_signed_credentials_removed_from_preserved_media(tmp_path, extension):
    source, signed = tmp_path / ("source" + extension), tmp_path / ("signed" + extension)
    if extension == ".mp4":
        if not shutil.which("ffmpeg"):
            pytest.skip("FFmpeg required")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=64x48:r=10", "-t", "0.5", "-c:v", "libx264", "-y", str(source)], check=True, timeout=30)
    else:
        Image.new("RGB", (32, 24), (43, 109, 151)).save(source)
    settings = c2pa.Settings.from_dict({"verify": {"remote_manifest_fetch": False, "ocsp_fetch": False}})
    with settings, c2pa.Context(settings=settings) as context, c2pa.Signer.from_info(signer_info()) as signer:
        manifest = {"claim_generator_info": [{"name": "Provenance Lab test", "version": "2.0"}], "title": "Generated synthetic test fixture", "assertions": [{"label": "c2pa.actions", "data": {"actions": [{"action": "c2pa.created", "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/algorithmicMedia"}]}}]}
        with c2pa.Builder(manifest, context=context) as builder:
            builder.sign_file(source, signed, signer)
    report, output = execute(signed, tmp_path, "metadata_copy", "medium", {"filename": signed.name, "model": "Synthetic test fixture"}, lambda _: None)
    assert report["before"]["c2pa"]["status"] == "present", report["before"]["c2pa"]
    assert report["after"]["c2pa"]["status"] == "not_found", report["after"]["c2pa"]
    assert report["verification"]["original_unchanged"] is True
    assert report["verification"]["packet_hashes_identical" if extension == ".mp4" else "pixel_identical"] is True
    assert any(d["code"] == "algorithmicMedia" and d["channel"] == "Active C2PA action"
               for d in report["before"]["source_declarations"])
    assert not report["after"]["source_declarations"]
    if extension == ".mp4":
        verify_dir = tmp_path / "verified"
        verify_dir.mkdir()
        checked, clean = execute(signed, verify_dir, "verified_video", "medium",
                                 {"filename": signed.name, "model": "Unknown generator"}, lambda _: None)
        assert checked["before"]["c2pa"]["status"] == "present"
        assert checked["after"]["c2pa"]["status"] == "not_found"
        assert checked["verification"]["timing_identical"] and clean.is_file()
