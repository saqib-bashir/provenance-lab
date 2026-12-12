"""End-to-end local platform processing, comparison lineage and downloads."""
import io
import json
import threading
from types import SimpleNamespace
import zipfile

import pytest

from test_app import client, png_bytes, video_bytes, upload, completed, finished, sha256
import app as application


def test_processing_profiles_are_explicit_local_research_settings(client):
    response = client.get("/api/processing-profiles")
    assert response.status_code == 200
    data = response.json()
    assert "not Instagram" in data["scope"]
    assert {p["id"] for p in data["profiles"]} == {"mobile_720p", "mobile_1080p", "vp9_720p"}
    assert all(p["simulation"] is True for p in data["profiles"])
    assert all(p["client"]["fps"] == 30 for p in data["profiles"])


def test_processing_set_links_same_source_and_exposes_verified_intermediates(client, video_bytes):
    parent = upload(client, video_bytes, "owned.mp4")
    completed(client, parent)
    url = f"/api/jobs/{parent}/processing-variants"
    response = client.post(url, json={"profile": "mobile_720p"})
    assert response.status_code == 202, response.text
    jobs = response.json()["jobs"]
    assert {j["operation"] for j in jobs} == {"metadata_copy", "social_transcode", "strip_social_transcode"}
    repeated = client.post(url, json={"profile": "mobile_720p"})
    assert {j["id"] for j in repeated.json()["jobs"]} == {j["id"] for j in jobs}
    assert len(client.get("/api/jobs").json()["jobs"]) == 4
    reports = {}
    for row in jobs:
        job = finished(client, row["id"], timeout=90)
        assert job["status"] == "completed", job
        report = job["report"]
        reports[row["operation"]] = report
        assert report["before"]["sha256"] == sha256(video_bytes)
        assert report["study_id"] == parent
        assert report["verification"]["original_unchanged"] is True
        assert client.get(f"/api/jobs/{row['id']}/files/original").content == video_bytes
        if row["operation"] == "metadata_copy":
            assert client.get(f"/api/jobs/{row['id']}/files/client").status_code == 404
            continue
        pipeline = report["pipeline"]
        assert pipeline["profile_id"] == "mobile_720p"
        assert pipeline["simulation"] is True
        assert pipeline["strip_first"] == (row["operation"] == "strip_social_transcode")
        expected_stages = ["client", "delivery"] if row["operation"] == "social_transcode" else ["stripped", "client", "delivery"]
        assert [s["id"] for s in pipeline["stages"]] == expected_stages
        previous_hash = report["before"]["sha256"]
        for stage in pipeline["stages"]:
            assert stage["input_sha256"] == previous_hash
            previous_hash = stage["inspection"]["sha256"]
            if stage["id"] in {"client", "stripped"}:
                media = client.get(f"/api/jobs/{row['id']}/files/{stage['id']}")
                assert media.status_code == 200
                assert sha256(media.content) == stage["inspection"]["sha256"]
        assert previous_hash == report["after"]["sha256"]
        assert report["quality"]["status"] == "not_comparable"  # fixture is 8 fps; profile is 30 fps
        bundle = client.get(f"/api/jobs/{row['id']}/files/bundle")
        with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
            assert "PLATFORM_PROCESSING.md" in archive.namelist()
            assert json.loads(archive.read("report.json"))["pipeline"] == pipeline
    direct_tags = reports["social_transcode"]["after"]["metadata"]
    stripped_tags = reports["strip_social_transcode"]["after"]["metadata"]
    assert any(tag["key"] == "title" for tag in direct_tags)
    assert not any(tag["key"] == "title" for tag in stripped_tags)
    study = client.get(f"/api/jobs/{parent}/study").json()
    assert len(study["rows"]) == 4
    assert study["source_sha256"] == sha256(video_bytes)
    assert all(row["profile"] == "mobile_720p" for row in study["rows"] if row["job_id"] != parent)


def test_processing_upload_rejects_image_and_invalid_profile_without_creating_job(client, png_bytes):
    for operation in ("social_transcode", "strip_social_transcode"):
        response = client.post("/api/jobs", files={"file": ("owned.png", png_bytes)}, data={"operation": operation})
        assert response.status_code == 400
    response = client.post("/api/jobs", files={"file": ("owned.mp4", b"dummy")}, data={"operation": "social_transcode", "profile": "instagram_secret"})
    assert response.status_code == 422
    assert client.get("/api/jobs").json()["jobs"] == []
    parent = upload(client, png_bytes)
    completed(client, parent)
    assert client.post(f"/api/jobs/{parent}/processing-variants", json={"profile": "mobile_720p"}).status_code == 400
    assert client.post(f"/api/jobs/{parent}/processing-variants", json={"profile": "unknown"}).status_code == 422
    assert len(client.get("/api/jobs").json()["jobs"]) == 1


def test_processing_upload_accepts_explicit_vp9_profile(client, video_bytes):
    response = client.post("/api/jobs", files={"file": ("owned.mp4", video_bytes)}, data={"operation": "social_transcode", "profile": "vp9_720p"})
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    job = finished(client, job_id, timeout=90)
    assert job["status"] == "completed", job
    assert job["profile"] == "vp9_720p"
    assert job["report"]["pipeline"]["profile_id"] == "vp9_720p"
    streams = job["report"]["after"]["media"]["streams"]
    assert [s["codec_name"] for s in streams] == ["vp9", "opus"]
    assert client.get(f"/api/jobs/{job_id}/files/stripped").status_code == 404
    output = client.get(f"/api/jobs/{job_id}/files/output")
    assert sha256(output.content) == job["report"]["after"]["sha256"]


def test_processing_comparison_rejects_changed_baseline_bytes(client, video_bytes):
    parent = upload(client, video_bytes, "owned.mp4")
    completed(client, parent)
    (client.app.state.root / parent / "original.mp4").write_bytes(video_bytes + b"changed")
    response = client.post(f"/api/jobs/{parent}/processing-variants", json={"profile": "mobile_720p"})
    assert response.status_code == 409
    assert len(client.get("/api/jobs").json()["jobs"]) == 1


def test_intermediate_download_cannot_traverse_job_directory(client, png_bytes):
    parent = upload(client, png_bytes)
    report = completed(client, parent)["report"]
    report["pipeline"] = {"stages": [{"id": "client", "inspection": {"name": "../outside.mp4"}}]}
    (client.app.state.root / parent / "report.json").write_text(json.dumps(report))
    assert client.get(f"/api/jobs/{parent}/files/client").status_code == 404


def test_processing_upload_checks_full_profile_space_and_cleans_rejection(client, monkeypatch):
    # A plausible long clip footprint exceeds the old 4 GiB admission check.
    # Stub ffprobe, not the estimator, to avoid encoding a 30-minute fixture.
    free = 4 * 1024 ** 3 + 64 * 1024 ** 2
    monkeypatch.setattr(application.shutil, "disk_usage", lambda _: SimpleNamespace(free=free))
    monkeypatch.setattr(application, "probe", lambda _: {"format": {"duration": "1800"}})
    queued = []
    monkeypatch.setattr(application, "execute", lambda *args, **kwargs: queued.append(args))
    response = client.post("/api/jobs", files={"file": ("long.mp4", b"x" * (128 * 1024 ** 2))},
                           data={"operation": "strip_social_transcode", "profile": "mobile_1080p"})
    assert response.status_code == 507, response.text
    assert queued == []
    assert client.app.state.jobs == {}
    assert list(client.app.state.root.iterdir()) == []


@pytest.mark.parametrize("duration", [None, "NaN", "Infinity", "0", "-1", "1800.1"])
def test_processing_upload_rejects_unusable_duration_without_leaking_reservation(client, monkeypatch, duration):
    monkeypatch.setattr(application, "probe", lambda _: {"format": {"duration": duration}})
    response = client.post("/api/jobs", files={"file": ("invalid.mp4", b"invalid")},
                           data={"operation": "social_transcode"})
    assert response.status_code == 422, response.text
    assert "duration" in response.json()["detail"]
    assert client.app.state.jobs == {}
    assert list(client.app.state.root.iterdir()) == []


@pytest.mark.parametrize("terminal_status", ["completed", "failed"])
def test_processing_upload_reserves_space_until_terminal_status(client, png_bytes, monkeypatch, terminal_status):
    free = 4 * 1024 ** 3 + 256 * 1024 ** 2
    monkeypatch.setattr(application.shutil, "disk_usage", lambda _: SimpleNamespace(free=free))
    monkeypatch.setattr(application, "probe", lambda _: {"format": {"duration": "1800"}})
    started, release = threading.Event(), threading.Event()

    def paused_execute(source, *args, **kwargs):
        started.set()
        if not release.wait(15):
            raise RuntimeError("Test failed to release the worker")
        if terminal_status == "failed":
            raise ValueError("Intentional test worker failure")
        return {"before": {"sha256": application.digest(source)}}, None

    monkeypatch.setattr(application, "execute", paused_execute)
    try:
        response = client.post("/api/jobs", files={"file": ("long.mp4", b"stand-in")},
                               data={"operation": "social_transcode", "profile": "mobile_1080p"})
        # This would fail if the second admission check counted its own 1 GiB reservation.
        assert response.status_code == 202, response.text
        first = response.json()["id"]
        assert started.wait(5)
        assert client.app.state.jobs[first]["disk_reservation_bytes"] > 3 * 1024 ** 3
        denied = client.post("/api/jobs", files={"file": ("next.png", png_bytes)})
        assert denied.status_code == 507, denied.text
        assert len(client.app.state.jobs) == 1
        assert len(list(client.app.state.root.iterdir())) == 1
    finally:
        release.set()
    assert finished(client, first)["status"] == terminal_status
    # The recorded reservation remains historical; terminal jobs no longer consume it.
    accepted = client.post("/api/jobs", files={"file": ("next.png", png_bytes)})
    assert accepted.status_code == 202, accepted.text
    assert finished(client, accepted.json()["id"])["status"] == terminal_status


def test_processing_comparison_space_check_is_atomic_and_reserves_all_variants(client, video_bytes, png_bytes, monkeypatch):
    parent = upload(client, video_bytes, "owned.mp4")
    report = completed(client, parent)["report"]
    # Exercise long-duration planning with a small, hash-valid source fixture.
    report["before"]["media"]["duration"] = 1800
    (client.app.state.root / parent / "report.json").write_text(json.dumps(report))
    free = 5 * 1024 ** 3
    monkeypatch.setattr(application.shutil, "disk_usage", lambda _: SimpleNamespace(free=free))
    url = f"/api/jobs/{parent}/processing-variants"
    rejected = client.post(url, json={"profile": "mobile_1080p"})
    assert rejected.status_code == 507, rejected.text
    assert set(client.app.state.jobs) == {parent}
    assert {p.name for p in client.app.state.root.iterdir()} == {parent}

    free = 9 * 1024 ** 3
    started, release = threading.Event(), threading.Event()

    def paused_execute(source, *args, **kwargs):
        started.set()
        if not release.wait(15):
            raise RuntimeError("Test failed to release the worker")
        return {"before": {"sha256": application.digest(source)}}, None

    monkeypatch.setattr(application, "execute", paused_execute)
    try:
        response = client.post(url, json={"profile": "mobile_1080p"})
        assert response.status_code == 202, response.text
        children = response.json()["jobs"]
        assert len(children) == 3
        assert started.wait(5)
        assert all(client.app.state.jobs[j["id"]]["disk_reservation_bytes"] > 0 for j in children)
        # Three active children leave an active-job slot, but their disk is reserved.
        denied = client.post("/api/jobs", files={"file": ("next.png", png_bytes)})
        assert denied.status_code == 507, denied.text
        assert len(client.app.state.jobs) == 4
    finally:
        release.set()
    for child in children:
        assert finished(client, child["id"])["status"] == "completed"
