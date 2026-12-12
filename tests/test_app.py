"""User-visible workflow, evidence integrity, and local service integration tests."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as application
from lab import engine


def sha256(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def client(tmp_path):
    instance = application.create_app(tmp_path / "jobs")
    with TestClient(instance, base_url="http://127.0.0.1") as session:
        health = session.get("/api/health")
        assert health.status_code == 200
        session.headers["X-Lab-Token"] = health.json()["csrf_token"]
        yield session


@pytest.fixture
def png_bytes():
    image = Image.new("RGB", (37, 23), (18, 91, 143))
    for x in range(image.width):
        image.putpixel((x, x % image.height), (x * 5 % 256, 19, 211))
    text = PngImagePlugin.PngInfo()
    text.add_text("Comment", "Owned research sample")
    text.add_text("Software", "TEST declared AI provider")
    exif = Image.Exif()
    exif[305] = "EXIF research generator"
    output = io.BytesIO()
    image.save(output, format="PNG", pnginfo=text, exif=exif)
    return output.getvalue()


@pytest.fixture
def jpeg_bytes():
    image = Image.new("RGB", (32, 24), (175, 32, 104))
    exif = Image.Exif()
    exif[305] = "EXIF research generator"
    exif[315] = "Research owner"
    output = io.BytesIO()
    image.save(output, format="JPEG", quality=96, exif=exif)
    return output.getvalue()


def upload(client, payload, filename="sample.png", operation="inspect", strength="medium"):
    response = client.post(
        "/api/jobs",
        files={"file": (filename, payload, "application/octet-stream")},
        data={"operation": operation, "strength": strength, "source_model": "Seedance 2.5 (user declaration)"},
    )
    assert response.status_code == 202, response.text
    return response.json()["id"]


def finished(client, job_id, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] not in {"queued", "running", "uploading"}:
            return job
        time.sleep(0.05)
    pytest.fail(f"Job {job_id} did not finish within {timeout} seconds")


def completed(client, job_id):
    job = finished(client, job_id)
    assert job["status"] == "completed", job
    return job


def pixels(data):
    with Image.open(io.BytesIO(data)) as image:
        return image.size, image.convert("RGBA").tobytes()


def test_inspection_preserves_original_and_scopes_findings(client, png_bytes):
    job_id = upload(client, png_bytes, "../nested/owned.png")
    job = completed(client, job_id)
    assert job["filename"] == "owned.png"
    assert "input_file" not in job and "output_file" not in job
    folder = client.app.state.root / job_id
    assert (folder / "original.png").read_bytes() == png_bytes
    assert not (client.app.state.root / "owned.png").exists()
    report = job["report"]
    assert report["before"]["sha256"] == sha256(png_bytes)
    assert report["before"]["synthid"]["status"] == "not_tested"
    assert report["after"] is None
    assert report["transform"] is None
    assert "User declaration" in report["source_model_evidence"]
    assert any(tag["key"] == "Software" for tag in report["before"]["metadata"])
    assert client.get(f"/api/jobs/{job_id}/files/original").content == png_bytes
    assert client.get(f"/api/jobs/{job_id}/files/output").status_code == 404
    assert client.get("/api/jobs").json()["jobs"][0]["id"] == job_id


@pytest.mark.parametrize("fixture,filename", [("png_bytes", "owned.png"), ("jpeg_bytes", "owned.jpg")])
def test_metadata_copy_preserves_pixels_and_original(client, request, fixture, filename):
    payload = request.getfixturevalue(fixture)
    job_id = upload(client, payload, filename, "metadata_copy")
    report = completed(client, job_id)["report"]
    original = client.get(f"/api/jobs/{job_id}/files/original").content
    output = client.get(f"/api/jobs/{job_id}/files/output").content
    assert original == payload
    assert report["before"]["sha256"] == sha256(payload)
    assert report["after"]["sha256"] == sha256(output)
    assert report["before"]["sha256"] != report["after"]["sha256"]
    assert pixels(original) == pixels(output)
    assert report["verification"]["pixel_identical"] is True
    assert report["verification"]["original_unchanged"] is True
    assert not any(tag["key"] in {"Software", "Artist", "Comment", "exif"} for tag in report["after"]["metadata"])
    assert report["after"]["synthid"]["status"] == "not_tested"


@pytest.mark.parametrize("strength,quality", [("low", 95), ("medium", 85), ("high", 70)])
def test_image_transcode_reports_measured_parameters(client, png_bytes, strength, quality):
    job_id = upload(client, png_bytes, operation="transcode", strength=strength)
    report = completed(client, job_id)["report"]
    assert report["transform"]["quality"] == quality
    assert report["after"]["media"]["format"] == "JPEG"
    assert (report["after"]["media"]["width"], report["after"]["media"]["height"]) == (37, 23)
    assert report["verification"]["decoded"] is True
    assert report["verification"]["original_unchanged"] is True
    assert report["before"]["sha256"] == sha256(png_bytes)


def test_corrupt_upload_fails_without_clean_report(client):
    job_id = upload(client, b"This is not PNG media", "claimed.png")
    job = finished(client, job_id)
    assert job["status"] == "failed"
    assert job["error"]
    assert "report" not in job
    assert client.get(f"/api/jobs/{job_id}/files/report").status_code == 409


def test_mislabeled_image_fails(client, jpeg_bytes):
    job_id = upload(client, jpeg_bytes, "misleading.png")
    job = finished(client, job_id)
    assert job["status"] == "failed"
    assert "does not match" in job["error"]


def test_local_host_origin_and_token_guards(client):
    assert client.get("/api/health", headers={"Host": "attacker.example"}).status_code == 403
    assert client.get("/api/health", headers={"Origin": "https://attacker.example"}).status_code == 403
    assert client.get("/api/health", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/api/health", headers={"Origin": "http://127.0.0.1"}).status_code == 200
    assert client.delete("/api/jobs/invalid", headers={"X-Lab-Token": ""}).status_code == 403
    assert client.delete("/api/jobs/invalid", headers={"X-Lab-Token": "incorrect"}).status_code == 403
    healthy = client.get("/api/health")
    assert healthy.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in healthy.headers["content-security-policy"]
    assert healthy.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("size,expected", [(str(application.MAX_BYTES + 1024 * 1024 + 1), 413), ("-1", 413), ("not-an-integer", 400)])
def test_oversized_or_invalid_declared_size_rejected(client, size, expected):
    response = client.post("/api/jobs", content=b"", headers={"Content-Length": size})
    assert response.status_code == expected
    assert client.get("/api/jobs").json()["jobs"] == []


def test_small_mutation_body_bound(client):
    response = client.post("/api/jobs/invalid/observations", content=b"", headers={"Content-Length": "16385"})
    assert response.status_code == 413


def test_invalid_job_path_and_input_rejected(client):
    assert client.get("/api/jobs/not-a-job").status_code == 404
    assert client.get("/api/jobs/" + "a" * 32).status_code == 404
    assert client.delete("/api/jobs/not-a-job").status_code == 404
    response = client.post("/api/jobs", files={"file": ("owned.exe", b"anything")})
    assert response.status_code == 400
    assert client.get("/api/jobs").json()["jobs"] == []


def test_observations_bind_hash_and_exports_escape_formulas(client, png_bytes):
    job_id = upload(client, png_bytes, operation="metadata_copy")
    report = completed(client, job_id)["report"]
    for asset in ("original", "output"):
        response = client.post(f"/api/jobs/{job_id}/observations", json={
            "asset": asset,
            "detector": "=HYPERLINK(\"https://example.test\")",
            "result": "inconclusive",
            "notes": "  @SUM(1+1)\nRaw observation with comma, quote \" and newline",
            "evidence_url": "https://example.test/evidence",
            "asset_sha256": "attempted-client-substitution",
        })
        assert response.status_code == 200, response.text
        saved = response.json()["report"]["observations"][-1]
        assert saved["asset_sha256"] == report["before" if asset == "original" else "after"]["sha256"]
        assert "not independently verified" in saved["evidence_type"]
    final_report = client.get(f"/api/jobs/{job_id}/files/report").json()
    assert len(final_report["observations"]) == 2
    assert client.get(f"/api/jobs/{job_id}").json()["observation_count"] == 2
    csv_response = client.get(f"/api/jobs/{job_id}/files/csv")
    rows = list(csv.DictReader(io.StringIO(csv_response.text)))
    assert len(rows) == 2
    assert all(row["detector"].startswith("'=") for row in rows)
    assert all(row["notes"].startswith("'  @") for row in rows)
    assert rows[0]["sha256"] == report["before"]["sha256"]
    bundle = client.get(f"/api/jobs/{job_id}/files/bundle")
    assert bundle.status_code == 200
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        assert set(archive.namelist()) == {"report.json", "observations.csv", "README.txt", "RESEARCH_GUIDE.md", "comparison-study.json", "DETECTOR_ACCESS.md", "REFERENCES.md", "THESIS_NOTES.md"}
        assert json.loads(archive.read("report.json")) == final_report
        assert archive.read("observations.csv").decode() == csv_response.text
        assert "SHA-256" in archive.read("README.txt").decode()


@pytest.mark.parametrize("asset", ["original", "output"])
@pytest.mark.parametrize("mutation", ["changed", "missing"])
def test_manual_observations_reject_changed_or_missing_assets(client, png_bytes, asset, mutation):
    job_id = upload(client, png_bytes, operation="metadata_copy")
    completed(client, job_id)
    path = client.app.state.root / job_id / (asset + ".png")
    if mutation == "changed":
        path.write_bytes(path.read_bytes() + b"changed after inspection")
    else:
        path.unlink()
    response = client.post(f"/api/jobs/{job_id}/observations", json={
        "asset": asset, "detector": "Manual observation", "result": "not_detected",
    })
    assert response.status_code == 409, response.text
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["observation_count"] == 0
    assert job["report"]["observations"] == []


def test_invalid_observations_do_not_create_evidence(client, png_bytes):
    job_id = upload(client, png_bytes)
    completed(client, job_id)
    base = {"asset": "original", "detector": "External detector", "result": "detected"}
    assert client.post(f"/api/jobs/{job_id}/observations", json={**base, "asset": "output"}).status_code == 400
    assert client.post(f"/api/jobs/{job_id}/observations", json={**base, "evidence_url": "javascript:alert(1)"}).status_code == 400
    assert client.post(f"/api/jobs/{job_id}/observations", json={**base, "result": "clean"}).status_code == 422
    assert client.get(f"/api/jobs/{job_id}").json()["observation_count"] == 0


def test_completed_job_deletion_removes_only_its_files(client, png_bytes):
    first = upload(client, png_bytes)
    second = upload(client, png_bytes)
    completed(client, first)
    completed(client, second)
    response = client.delete(f"/api/jobs/{first}")
    assert response.status_code == 200
    assert response.json() == {"deleted": True}
    assert not (client.app.state.root / first).exists()
    assert (client.app.state.root / second / "original.png").exists()
    assert client.get(f"/api/jobs/{first}").status_code == 404
    assert client.get(f"/api/jobs/{second}").status_code == 200


def test_active_job_cannot_be_deleted(client, png_bytes, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    original_execute = application.execute

    def waiting_execute(*args, **kwargs):
        started.set()
        if not release.wait(20):
            raise RuntimeError("Test release timed out")
        return original_execute(*args, **kwargs)

    monkeypatch.setattr(application, "execute", waiting_execute)
    try:
        job_id = upload(client, png_bytes)
        assert started.wait(5)
        assert client.delete(f"/api/jobs/{job_id}").status_code == 409
        assert (client.app.state.root / job_id / "original.png").is_file()
    finally:
        release.set()
    completed(client, job_id)


def test_c2pa_failure_is_reported_separately_from_absence(tmp_path, png_bytes, monkeypatch):
    path = tmp_path / "owned.png"
    path.write_bytes(png_bytes)
    monkeypatch.setattr(engine, "c2pa_inspect", lambda _: {"status": "error", "detail": "Corrupt manifest"})
    report = engine.scan(path)
    assert report["c2pa"]["status"] == "error"
    assert report["sha256"] == sha256(png_bytes)
    assert report["synthid"]["status"] == "not_tested"


def test_c2pa_subprocess_failure_does_not_report_not_found(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError("Detector process timed out")

    monkeypatch.setattr(engine, "run", fail)
    result = engine.c2pa_inspect(tmp_path / "anything.png")
    assert result["status"] == "error"
    assert "timed out" in result["detail"]


@pytest.fixture(scope="module")
def video_bytes(tmp_path_factory):
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("FFmpeg and FFprobe are required for video integration tests")
    path = tmp_path_factory.mktemp("video") / "owned.mp4"
    result = subprocess.run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
        "-f", "lavfi", "-i", "testsrc2=size=64x48:rate=8:duration=0.5",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000:duration=0.5",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-metadata", "title=Owned provenance research fixture",
        "-metadata", "comment=Declared test provider", "-movflags", "+faststart", str(path),
    ], capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    return path.read_bytes()


def test_video_metadata_copy_preserves_packets_and_original(client, video_bytes):
    job_id = upload(client, video_bytes, "owned.mp4", "metadata_copy")
    report = completed(client, job_id)["report"]
    assert report["before"]["sha256"] == sha256(video_bytes)
    assert report["verification"]["packet_hashes_identical"] is True
    assert report["verification"]["original_unchanged"] is True
    assert report["verification"]["decoded"] is True
    assert any(tag["key"] == "title" for tag in report["before"]["metadata"])
    assert not any(tag["key"] in {"title", "comment"} for tag in report["after"]["metadata"])
    assert client.get(f"/api/jobs/{job_id}/files/original").content == video_bytes
    output = client.get(f"/api/jobs/{job_id}/files/output").content
    assert sha256(output) == report["after"]["sha256"]


def test_video_transcode_reports_dimensions_streams_and_crf(client, video_bytes):
    job_id = upload(client, video_bytes, "owned.mp4", "transcode", "high")
    report = completed(client, job_id)["report"]
    after = report["after"]["media"]
    assert (after["width"], after["height"]) == (64, 48)
    assert report["transform"]["crf"] == 28
    assert [stream["codec_name"] for stream in after["streams"]] == ["h264", "aac"]
    assert report["verification"]["decoded"] is True
    assert report["verification"]["original_unchanged"] is True
    assert abs(report["verification"]["duration_delta_seconds"]) < 0.25


def test_comparison_set_has_same_source_is_idempotent_and_survives_parent_delete(client, png_bytes):
    parent = upload(client, png_bytes)
    completed(client, parent)
    response = client.post(f"/api/jobs/{parent}/variants")
    assert response.status_code == 202, response.text
    variants = response.json()["jobs"]
    assert {j["variant_key"] for j in variants} == {"metadata_copy", "transcode_low", "transcode_medium", "transcode_high"}
    ids = {j["id"] for j in variants}
    again = client.post(f"/api/jobs/{parent}/variants")
    assert {j["id"] for j in again.json()["jobs"]} == ids
    for item in variants:
        report = completed(client, item["id"])["report"]
        assert report["before"]["sha256"] == sha256(png_bytes)
        assert report["study_id"] == parent
        assert report["quality"]["status"] == "measured"
        assert report["quality"]["watermark_conclusion"] == "none"
        assert report["assessments"]["synthid"]["status"] == "not_tested"
    study = client.get(f"/api/jobs/{parent}/files/study").json()
    assert len(study["rows"]) == 5
    assert study["source_sha256"] == sha256(png_bytes)
    assert study["paired_observations"] == []
    assert client.delete(f"/api/jobs/{parent}").status_code == 200
    remaining = variants[0]["id"]
    assert client.get(f"/api/jobs/{remaining}/files/original").content == png_bytes
    assert client.get(f"/api/jobs/{remaining}/study").json()["study_id"] == parent
    assert {j["id"] for j in client.post(f"/api/jobs/{remaining}/variants").json()["jobs"]} == ids


def test_comparison_set_capacity_failure_is_atomic(client, png_bytes, monkeypatch):
    parent = upload(client, png_bytes)
    completed(client, parent)
    monkeypatch.setattr(application, "MAX_JOBS", 4)
    assert client.post(f"/api/jobs/{parent}/variants").status_code == 409
    assert len(client.get("/api/jobs").json()["jobs"]) == 1
    monkeypatch.setattr(application, "MAX_JOBS", 50)
    monkeypatch.setattr(application, "MAX_ACTIVE", 3)
    assert client.post(f"/api/jobs/{parent}/variants").status_code == 429
    assert len(list(client.app.state.root.iterdir())) == 1


def evidence_for(asset_hash, **changes):
    return {"schema": "provenance-lab.detector.v1", "asset_sha256": asset_hash,
            "detector": "Fixture only", "detector_version": "test-1", "result": "inconclusive",
            "scope": "Test schema only; no watermark detector", "observed_at": "2026-01-01T00:00:00Z",
            "raw_response": {"fixture": True}, **changes}


def test_evidence_import_binds_hash_and_retains_attribution_in_exports(client, png_bytes):
    job_id = upload(client, png_bytes, operation="metadata_copy")
    report = completed(client, job_id)["report"]
    evidence = evidence_for(report["after"]["sha256"], score=0.25, threshold=0.5)
    url = f"/api/jobs/{job_id}/evidence"
    assert client.post(url, json={"asset": "original", "evidence": evidence}).status_code == 422
    assert client.get(f"/api/jobs/{job_id}").json()["observation_count"] == 0
    response = client.post(url, json={"asset": "output", "evidence": evidence})
    assert response.status_code == 200, response.text
    saved = response.json()["report"]["observations"][-1]
    assert saved["source"] == "imported_evidence"
    assert saved["raw_response"] == {"fixture": True}
    assert saved["asset_sha256"] == report["after"]["sha256"]
    assert len(saved["evidence_sha256"]) == 64
    assert "not independently verified" in saved["evidence_type"]
    row = list(csv.DictReader(io.StringIO(client.get(f"/api/jobs/{job_id}/files/csv").text)))[0]
    assert row["source"] == "imported_evidence"
    assert row["score"] == "0.25" and row["threshold"] == "0.5"
    assert row["detector_version"] == "test-1"
    assert client.get(f"/api/jobs/{job_id}/study").json()["paired_observations"][0]["outcome"] == "missing_pair"


def test_unavailable_detector_never_records_negative(client, png_bytes):
    job_id = upload(client, png_bytes)
    completed(client, job_id)
    assert client.get("/api/detectors").json()["local"]["configured"] is False
    assert client.post(f"/api/jobs/{job_id}/detect", json={"asset": "original"}).status_code == 503
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["observation_count"] == 0
    assert job["detecting"] is False
    assert job["report"]["before"]["synthid"]["status"] == "not_tested"


def test_detector_run_blocks_deletion_and_retains_concurrent_observation(client, png_bytes, monkeypatch):
    job_id = upload(client, png_bytes)
    completed(client, job_id)
    monkeypatch.setattr(application, "capabilities", lambda _: {"local": {"configured": True}})
    started, release = threading.Event(), threading.Event()

    def detector(_config, path, asset, _scratch):
        started.set()
        assert release.wait(10)
        return {**evidence_for(asset["sha256"]), "source": "local_detector", "evidence_type": "Test fixture"}

    monkeypatch.setattr(application, "run_local", detector)
    result = []
    runner = threading.Thread(target=lambda: result.append(client.post(f"/api/jobs/{job_id}/detect", json={"asset": "original"})))
    runner.start()
    try:
        assert started.wait(5)
        assert client.delete(f"/api/jobs/{job_id}").status_code == 409
        assert client.post(f"/api/jobs/{job_id}/detect", json={"asset": "original"}).status_code == 429
        assert client.post(f"/api/jobs/{job_id}/observations", json={"asset": "original", "detector": "Manual control", "result": "not_tested"}).status_code == 200
    finally:
        release.set()
        runner.join(10)
    assert result[0].status_code == 200, result[0].text
    assert result[0].json()["detecting"] is False
    report = client.get(f"/api/jobs/{job_id}").json()["report"]
    assert len(report["observations"]) == 2
    assert {o["source"] for o in report["observations"]} == {"manual", "local_detector"}
    assert report["detector_attempts"][0]["status"] == "completed"
    executed = next(o for o in report["observations"] if o["source"] == "local_detector")
    assert executed["attempt_id"] == report["detector_attempts"][0]["id"]


def test_detector_failure_releases_slot_without_creating_result(client, png_bytes, monkeypatch):
    job_id = upload(client, png_bytes)
    completed(client, job_id)
    monkeypatch.setattr(application, "capabilities", lambda _: {"local": {"configured": True}})
    def failed(*_args):
        raise ValueError("Test detector timeout")
    monkeypatch.setattr(application, "run_local", failed)
    for _ in range(2):
        response = client.post(f"/api/jobs/{job_id}/detect", json={"asset": "original"})
        assert response.status_code == 422
        assert "timeout" in response.json()["detail"]
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["detecting"] is False and job["observation_count"] == 0
    assert len(job["report"]["detector_attempts"]) == 2
    assert all(a["status"] == "failed" for a in job["report"]["detector_attempts"])


def test_interrupted_detector_attempt_recovers_without_conclusion(client, png_bytes):
    job_id = upload(client, png_bytes)
    completed(client, job_id)
    folder = client.app.state.root / job_id
    saved = json.loads((folder / "job.json").read_text())
    saved["detecting"] = True
    (folder / "job.json").write_text(json.dumps(saved))
    report = json.loads((folder / "report.json").read_text())
    report["detector_attempts"] = [{"id": "fixture", "status": "running", "asset": "original"}]
    (folder / "report.json").write_text(json.dumps(report))
    with TestClient(application.create_app(client.app.state.root), base_url="http://127.0.0.1") as restarted:
        job = restarted.get(f"/api/jobs/{job_id}").json()
        assert job["status"] == "completed" and job["detecting"] is False
        assert job["report"]["detector_attempts"][0]["status"] == "interrupted"
        assert job["report"]["observations"] == []


def test_malformed_local_config_is_visible_unavailable_status(client):
    (client.app.state.root.parent / "detector.json").write_text("[]")
    response = client.get("/api/detectors")
    assert response.status_code == 200
    assert response.json()["local"]["configured"] is False
    assert "JSON object" in response.json()["local"]["detail"]


@pytest.mark.parametrize("ext", ["png", "webp", "jpg"])
def test_rebuild_gpt_image_as_png(client, ext):
    image = Image.new("RGBA", (23, 19), (73, 25, 111, 132))
    packet = ('<x xmlns:d="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" '
              'd:DigitalSourceType="http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"/>')
    data = io.BytesIO()
    if ext == "png":
        info = PngImagePlugin.PngInfo()
        info.add_itxt("XML:com.adobe.xmp", packet)
        image.save(data, "PNG", pnginfo=info)
    else:
        if ext == "jpg":
            image = image.convert("RGB")
        image.save(data, "JPEG" if ext == "jpg" else "WEBP", xmp=packet.encode())
    r = client.post("/api/jobs", files={"file": ("sample." + ext, data.getvalue())},
                    data={"operation": "pixel_copy", "source_model": "gpt-image-2.5-sunburst"})
    job_id = r.json()["id"]
    report = completed(client, job_id)["report"]
    assert report["source_model"] == "gpt-image-2.5-sunburst"
    assert report["before"]["source_declarations"][0]["code"] == "trainedAlgorithmicMedia"
    assert report["after"]["source_declarations"] == []
    assert report["after"]["media"]["format"] == "PNG"
    assert report["verification"]["pixel_identical"]
    assert pixels(client.get(f"/api/jobs/{job_id}/files/output").content) == pixels(data.getvalue())


def test_platform_checks_are_separate_and_hash_bound(client, png_bytes):
    job_id = upload(client, png_bytes, operation="metadata_copy")
    job = completed(client, job_id)
    url = f"/api/jobs/{job_id}"
    check = dict(asset="output", platform="Instagram", surface="menu", disclosure="unknown",
                 result="no_label_visible", observed_at="2025-05-17T12:30:00+10:00", context="pilot-1")
    for change in [dict(observed_at="2025-05-17T12:30:00"), dict(attribution="automatic"),
                   dict(result="label_visible"), dict(context=" "), dict(observed_at="2099-01-01T00:00:00Z")]:
        assert client.post(url + "/platform-checks", json={**check, **change}).status_code in {400, 422}
    assert client.post(url + "/platform-checks", json=check).status_code == 200
    visible = dict(check, asset="original", result="label_visible", wording="AI info", attribution="creator")
    assert client.post(url + "/platform-checks", json=visible).status_code == 200
    study = client.get(url + "/study").json()
    assert study["paired_observations"] == []
    assert len(study["platform_checks"]) == 2
    first = study["platform_checks"][0]
    assert first["asset_sha256"] == job["report"]["after"]["sha256"] == study["rows"][0]["output_sha256"]
    assert first["observed_at"] == "2025-05-17T02:30:00+00:00"
    rows = list(csv.DictReader(io.StringIO(client.get(url + "/files/csv").text)))
    assert rows[1]["wording"] == "AI info" and rows[0]["surface"] == "menu"
    assert client.post(url + "/observations", json=dict(asset="output", detector="TikTok", result="not_detected")).status_code == 400
    (client.app.state.root / job_id / "output.png").write_bytes(b"changed")
    assert client.post(url + "/platform-checks", json=check).status_code == 409


def test_pixel_rebuild_rejects_video_and_high_precision(client):
    assert client.post("/api/jobs", files={"file": ("a.mp4", b"data")},
                       data={"operation": "pixel_copy"}).status_code == 400
    image = io.BytesIO()
    Image.new("I;16", (15, 10), 1024).save(image, "PNG")
    job = finished(client, upload(client, image.getvalue(), operation="pixel_copy"))
    assert job["status"] == "failed"


def test_verified_cleanup_api(client, video_bytes, png_bytes):
    assert client.post("/api/jobs", files={"file": ("still.png", png_bytes)},
                       data={"operation": "verified_video"}).status_code == 400
    job_id = upload(client, video_bytes, "research.mp4", "verified_video")
    report = completed(client, job_id)["report"]
    proof = report["verification"]
    assert proof["original_tracks"] == proof["output_tracks"]
    assert [s["type"] for s in proof["original_tracks"]] == ["video", "audio"]
    assert proof["original_tracks"][0]["frames_or_blocks"] == 4
    assert proof["original_tracks"][1]["frames_or_blocks"] > 0
    assert not any(t["key"] in {"title", "comment"} for t in report["after"]["metadata"])
    output = client.get(f"/api/jobs/{job_id}/files/output").content
    assert sha256(output) == report["after"]["sha256"] != sha256(video_bytes)
    assert proof["timing_identical"] and proof["packet_hashes_identical"]
    assert report["after"]["synthid"]["status"] == "not_tested"
    assert not list((client.app.state.root / job_id).glob("verify-*"))
    bundle = client.get(f"/api/jobs/{job_id}/files/bundle")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        assert "VERIFIED_VIDEO.md" in archive.namelist()
        assert json.loads(archive.read("report.json"))["verification"] == proof
