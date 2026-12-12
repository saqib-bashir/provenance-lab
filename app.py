"""Provenance Lab — private, local research workbench."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import csv
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import threading
from typing import Literal
import uuid
import webbrowser
import zipfile

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from pydantic import AwareDatetime, BaseModel, Field, ConfigDict
from datetime import datetime, timezone
import uvicorn
from lab.engine import EXTENSIONS, VIDEO_EXTENSIONS, execute, utcnow, digest, probe
from lab.processing import public_profiles
from lab.detectors import capabilities, parse_evidence, run_local
from lab.studies import paired_observations
from lab.launcher import WorkspaceInUse, reserve_loopback_port, workspace_lease

APP_DIR = Path(__file__).resolve().parent
VERSION = "2.4.0"
PROCESSING_OPERATIONS = {"social_transcode", "strip_social_transcode"}
MAX_BYTES = 1024 * 1024 * 1024
MAX_JOBS = 50
MAX_ACTIVE = 4
ACTIVE_STATUSES = {"uploading", "queued", "running"}
LOCK = threading.RLock()


def atomic_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=True), encoding="utf-8")
    tmp.replace(path)


class Observation(BaseModel):
    asset: Literal["original", "output"]
    detector: str = Field(min_length=1, max_length=120)
    result: Literal["detected", "not_detected", "inconclusive", "not_tested"]
    notes: str = Field(default="", max_length=4000)
    evidence_url: str = Field(default="", max_length=2000)
    detector_version: str = Field(default="unspecified", min_length=1, max_length=120)
    scope: str = Field(default="unspecified", min_length=1, max_length=2000)


class AssetChoice(BaseModel):
    asset: Literal["original", "output"]


class PlatformCheck(AssetChoice):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    platform: Literal["TikTok", "Instagram", "Facebook", "Threads"]
    surface: Literal["post", "menu", "upload_preview", "notification"]
    disclosure: Literal["yes", "no", "unknown"]
    result: Literal["label_visible", "no_label_visible", "unclear"]
    attribution: Literal["automatic", "creator", "platform_tool", "unknown"] = "unknown"
    observed_at: AwareDatetime
    wording: str = Field(default="", max_length=500)
    context: str = Field(min_length=1, max_length=200)
    notes: str = Field(default="", max_length=2000)


class EvidenceImport(AssetChoice):
    evidence: dict


class ProcessingRequest(BaseModel):
    profile: Literal["mobile_720p", "mobile_1080p", "vp9_720p"] = "mobile_720p"


def processing_duration(value):
    try:
        seconds = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("Video duration must be known and no longer than 30 minutes") from exc
    if not math.isfinite(seconds) or seconds <= 0 or seconds > 1800:
        raise ValueError("Video duration must be known and no longer than 30 minutes")
    return seconds


def probe_processing_duration(path):
    return processing_duration(probe(path).get("format", {}).get("duration"))


def working_bytes(source_size, operation, profile=None, duration=None):
    """Conservative full-job allowance, including retained media and copy overhead."""
    projected = int(source_size) * 4
    if operation == "verified_video":
        projected += 256 * 1024 * 1024
    if operation == "pixel_copy":
        projected += 180 * 1024 * 1024
    if operation in PROCESSING_OPERATIONS:
        settings = next((p for p in public_profiles() if p["id"] == profile), None)
        if settings is None:
            raise ValueError("Unknown processing profile")
        seconds = processing_duration(duration)
        bitrate_kbps = sum(settings[part]["maxrate_kbps"] + settings[part]["audio_bitrate_kbps"] for part in ("client", "delivery"))
        projected += math.ceil(seconds * bitrate_kbps * 1000 / 8 * 1.2)
    return projected


def create_app(data_dir=None):
    root = Path(data_dir or os.environ.get("LAB_DATA_DIR", APP_DIR / "workspace" / "jobs")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lab")
    detector_config = root.parent / "detector.json"
    detector_slot = threading.BoundedSemaphore(1)
    jobs = {}
    for saved in root.glob("*/job.json"):
        try:
            job = json.loads(saved.read_text(encoding="utf-8"))
            if re.fullmatch(r"[0-9a-f]{32}", job["id"]) and saved.parent.name == job["id"]:
                if job.get("detecting"):
                    report_path = saved.parent / "report.json"
                    if report_path.is_file():
                        interrupted = json.loads(report_path.read_text(encoding="utf-8"))
                        for attempt in interrupted.get("detector_attempts", []):
                            if attempt.get("status") == "running":
                                attempt.update(status="interrupted", finished_at=utcnow(), error="Application stopped before detector completion; no conclusion recorded")
                        atomic_json(report_path, interrupted)
                job["detecting"] = False
                if job["status"] in {"queued", "running", "uploading"}:
                    job.update(status="failed", stage="Interrupted", error="Application stopped before completion. Upload again to rerun.")
                    atomic_json(saved, job)
                elif saved.is_file():
                    atomic_json(saved, job)
                jobs[job["id"]] = job
        except (ValueError, KeyError, OSError):
            continue

    @asynccontextmanager
    async def lifespan(app):
        yield
        pool.shutdown(wait=True)

    app = FastAPI(title="Provenance Lab", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.jobs = jobs
    app.state.root = root

    @app.middleware("http")
    async def local_guard(request: Request, call_next):
        if request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return JSONResponse({"detail": "Local host required"}, status_code=403)
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            return JSONResponse({"detail": "Cross-origin requests are not allowed"}, status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Cross-site requests are not allowed"}, status_code=403)
        if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
            if not secrets.compare_digest(request.headers.get("x-lab-token", ""), token):
                return JSONResponse({"detail": "Missing session token; reload the page"}, status_code=403)
            try:
                declared = int(request.headers.get("content-length", "0"))
            except ValueError:
                return JSONResponse({"detail": "Invalid request size"}, status_code=400)
            bound = MAX_BYTES + 1024 * 1024 if request.url.path == "/api/jobs" else (600 * 1024 if request.url.path.endswith("/evidence") else 16384)
            if declared < 0 or declared > bound:
                return JSONResponse({"detail": "Request exceeds the size limit"}, status_code=413)
            received = 0
            receive = request._receive

            async def limited_receive():
                nonlocal received
                message = await receive()
                received += len(message.get("body", b""))
                if received > bound:
                    raise HTTPException(413, "Request exceeds the size limit")
                return message

            request._receive = limited_receive
        response = await call_next(request)
        response.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "Content-Security-Policy": f"default-src 'self'; script-src 'nonce-{token}'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    def folder_for(job_id):
        if not re.fullmatch(r"[0-9a-f]{32}", job_id) or job_id not in jobs:
            raise HTTPException(404, "Job not found")
        folder = root / job_id
        if folder.is_symlink() or folder.resolve().parent != root:
            raise HTTPException(400, "Invalid job directory")
        return folder

    def save(job):
        atomic_json(folder_for(job["id"]) / "job.json", job)

    def require_disk_space(required, exclude_job_id=None):
        # Called under LOCK: reservations remain conservative as active jobs write.
        reserved = sum(j.get("disk_reservation_bytes", MAX_BYTES) for j in jobs.values()
                       if j["status"] in ACTIVE_STATUSES and j["id"] != exclude_job_id)
        if shutil.disk_usage(root).free - reserved < max(4 * MAX_BYTES, required):
            raise HTTPException(507, "Insufficient free disk space after active-job reservations")

    def public(job, include_report=True):
        value = {k: v for k, v in job.items() if k not in {"input_file", "output_file", "disk_reservation_bytes"}}
        report = folder_for(job["id"]) / "report.json"
        if include_report and job["status"] == "completed" and report.is_file():
            value["report"] = json.loads(report.read_text(encoding="utf-8"))
        return value

    def worker(job_id):
        with LOCK:
            job = jobs[job_id]
            job.update(status="running", stage="Inspecting original")
            save(job)
        folder = folder_for(job_id)

        def stage(message):
            with LOCK:
                job["stage"] = message
                save(job)

        try:
            options = {"profile": job.get("profile", "mobile_720p")} if job["operation"] in PROCESSING_OPERATIONS else {}
            report, output = execute(folder / job["input_file"], folder, job["operation"], job["strength"], {"filename": job["filename"], "model": job["source_model"]}, stage, **options)
            report["job_id"] = job_id
            report["application_version"] = VERSION
            report["study_id"] = job.get("study_id", job_id)
            if job.get("comparison_kind"):
                report["comparison_kind"] = job["comparison_kind"]
            if job.get("source_sha256") and report["before"]["sha256"] != job["source_sha256"]:
                raise ValueError("Comparison-set source hash no longer matches its baseline")
            with LOCK:
                atomic_json(folder / "report.json", report)
                job.update(status="completed", stage="Complete", output_file=output.name if output else None, completed_at=utcnow())
                save(job)
        except Exception as exc:
            with LOCK:
                job.update(status="failed", stage="Failed", error=str(exc)[:3000])
                save(job)

    @app.get("/", response_class=HTMLResponse)
    def index():
        content = (APP_DIR / "static" / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(content.replace("<script>", f'<script nonce="{token}">'))

    @app.get("/api/health")
    def health():
        return {"version": VERSION, "ffmpeg": bool(os.environ.get("LAB_FFMPEG") or shutil.which("ffmpeg")), "ffprobe": bool(os.environ.get("LAB_FFPROBE") or shutil.which("ffprobe")), "c2pa": importlib.util.find_spec("c2pa") is not None, "pillow": importlib.util.find_spec("PIL") is not None, "limits": {"max_upload_mb": MAX_BYTES // (1024 * 1024), "max_jobs": MAX_JOBS, "max_active": MAX_ACTIVE}, "csrf_token": token}

    @app.get("/api/jobs")
    def list_jobs():
        with LOCK:
            return {"jobs": [public(j, False) for j in sorted(jobs.values(), key=lambda j: j["created_at"], reverse=True)]}

    @app.get("/api/detectors")
    def detector_capabilities():
        return capabilities(detector_config)

    @app.get("/api/processing-profiles")
    def processing_profiles():
        return {"profiles": public_profiles(), "scope": "Local two-stage research transcodes. These are explicit experimental presets, not Instagram's proprietary settings or a TikTok labeling prediction."}

    @app.post("/api/jobs", status_code=202)
    async def create_job(file: UploadFile = File(...), operation: Literal["inspect", "verified_video", "metadata_copy", "pixel_copy", "transcode", "social_transcode", "strip_social_transcode"] = Form("inspect"), strength: Literal["low", "medium", "high"] = Form("medium"), source_model: str = Form(""), profile: Literal["mobile_720p", "mobile_1080p", "vp9_720p"] = Form("mobile_720p")):
        name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not name or len(name) > 240 or any(ord(c) < 32 for c in name):
            raise HTTPException(400, "A valid filename is required")
        ext = Path(name).suffix.lower()
        if ext not in EXTENSIONS:
            raise HTTPException(400, "Supported: JPG, PNG, WebP, MP4, MOV, M4V, MKV, WebM")
        if operation == "verified_video" and ext not in VIDEO_EXTENSIONS:
            raise HTTPException(400, "Verified cleanup requires a video")
        if operation == "pixel_copy" and ext in VIDEO_EXTENSIONS:
            raise HTTPException(400, "PNG rebuild requires a still image")
        if operation in PROCESSING_OPERATIONS and ext not in VIDEO_EXTENSIONS:
            raise HTTPException(400, "Social-platform processing supports videos only")
        if len(source_model) > 200:
            raise HTTPException(400, "Source model must be at most 200 characters")
        with LOCK:
            if len(jobs) >= MAX_JOBS:
                raise HTTPException(409, "History is full. Delete an old job before uploading.")
            if sum(j["status"] in ACTIVE_STATUSES for j in jobs.values()) >= MAX_ACTIVE:
                raise HTTPException(429, "Four jobs are already active. Wait for completion.")
            require_disk_space(MAX_BYTES)
            job_id = uuid.uuid4().hex
            folder = root / job_id
            folder.mkdir()
            job = {"id": job_id, "filename": name, "operation": operation, "strength": strength, "source_model": source_model.strip(), "status": "uploading", "stage": "Receiving file", "created_at": utcnow(), "error": None, "input_file": "original" + ext, "output_file": None, "observation_count": 0, "disk_reservation_bytes": MAX_BYTES}
            if operation in PROCESSING_OPERATIONS:
                job["profile"] = profile
            jobs[job_id] = job
            save(job)
        try:
            count = 0
            with (folder / job["input_file"]).open("xb") as target:
                while block := await file.read(1024 * 1024):
                    count += len(block)
                    if count > MAX_BYTES:
                        raise HTTPException(413, "File exceeds the 1 GB limit")
                    target.write(block)
            if count == 0:
                raise HTTPException(400, "File is empty")
            duration = None
            if operation in PROCESSING_OPERATIONS:
                try:
                    duration = await run_in_threadpool(probe_processing_duration, folder / job["input_file"])
                except (OSError, ValueError) as exc:
                    raise HTTPException(422, str(exc)[:2000]) from exc
            reservation = working_bytes(count, operation, profile, duration)
            with LOCK:
                require_disk_space(reservation, exclude_job_id=job_id)
                job.update(status="queued", stage="Queued", disk_reservation_bytes=reservation)
                save(job)
                pool.submit(worker, job_id)
                return public(job, False)
        except BaseException:
            with LOCK:
                jobs.pop(job_id, None)
                shutil.rmtree(folder)
            raise
        finally:
            await file.close()

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        with LOCK:
            folder_for(job_id)
            return public(jobs[job_id])

    @app.post("/api/jobs/{job_id}/variants", status_code=202)
    def create_variants(job_id: str):
        specifications = [("metadata_copy", "medium", "metadata_copy")] + [("transcode", level, "transcode_" + level) for level in ("low", "medium", "high")]
        return queue_variants(job_id, specifications)

    @app.post("/api/jobs/{job_id}/processing-variants", status_code=202)
    def create_processing_variants(job_id: str, data: ProcessingRequest):
        specifications = [(op, "medium", f"processing_{data.profile}_{op}") for op in ("metadata_copy", "social_transcode", "strip_social_transcode")]
        return queue_variants(job_id, specifications, profile=data.profile)

    def queue_variants(job_id, specifications, profile=None):
        with LOCK:
            folder = folder_for(job_id)
            parent = jobs[job_id]
            if parent["status"] != "completed":
                raise HTTPException(409, "Comparison sets require a completed baseline job")
            report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
            if profile and report["before"]["kind"] != "video":
                raise HTTPException(400, "Processing comparisons require a video baseline")
            source = folder / parent["input_file"]
            source_hash = report["before"]["sha256"]
            study_id = parent.get("study_id", job_id)
            existing = {j.get("variant_key"): j for j in jobs.values() if j.get("study_id") == study_id and j.get("source_sha256") == source_hash}
            missing = [spec for spec in specifications if spec[2] not in existing]
            if not missing:
                return {"study_id": study_id, "jobs": [public(existing[s[2]], False) for s in specifications]}
            if len(jobs) + len(missing) > MAX_JOBS:
                raise HTTPException(409, "Not enough history slots for this comparison set")
            active = sum(j["status"] in ACTIVE_STATUSES for j in jobs.values())
            if active + len(missing) > MAX_ACTIVE:
                raise HTTPException(429, "Wait for active jobs before creating a comparison set")
            source_size = source.stat().st_size
            reservations = {key: working_bytes(source_size, op, profile, report["before"]["media"].get("duration"))
                            for op, _, key in missing}
            require_disk_space(sum(reservations.values()))
            if digest(source) != source_hash:
                raise HTTPException(409, "Source no longer matches the baseline SHA-256")
            created = []
            try:
                for operation, strength, key in missing:
                    new_id = uuid.uuid4().hex
                    child_folder = root / new_id
                    child_folder.mkdir()
                    created.append(new_id)
                    child_input = child_folder / parent["input_file"]
                    # Application originals are immutable. A hard link survives deletion of any other job.
                    try:
                        os.link(source, child_input)
                    except OSError:
                        shutil.copyfile(source, child_input)
                    child = {"id": new_id, "filename": parent["filename"], "operation": operation, "strength": strength, "source_model": parent["source_model"], "status": "queued", "stage": "Queued", "created_at": utcnow(), "error": None, "input_file": child_input.name, "output_file": None, "observation_count": 0, "study_id": study_id, "source_sha256": source_hash, "variant_key": key, "disk_reservation_bytes": reservations[key]}
                    if profile:
                        child.update(profile=profile, comparison_kind="local_platform_processing")
                    jobs[new_id] = child
                    save(child)
                    existing[key] = child
            except Exception:
                for new_id in created:
                    child_folder = root / new_id
                    if child_folder.resolve().parent == root and not child_folder.is_symlink():
                        shutil.rmtree(child_folder)
                    jobs.pop(new_id, None)
                raise
            for new_id in created:
                pool.submit(worker, new_id)
            return {"study_id": study_id, "jobs": [public(existing[s[2]], False) for s in specifications]}

    def study_data(job_id):
        folder_for(job_id)
        selected = jobs[job_id]
        study_id = selected.get("study_id", job_id)
        members = [j for j in jobs.values() if j.get("study_id", j["id"]) == study_id]
        rows, reports, hashes = [], [], set()
        for job in sorted(members, key=lambda item: item["created_at"]):
            report_path = folder_for(job["id"]) / "report.json"
            report = json.loads(report_path.read_text(encoding="utf-8")) if job["status"] == "completed" and report_path.is_file() else None
            if report:
                reports.append(report)
                hashes.add(report["before"]["sha256"])
            rows.append({"job_id": job["id"], "source_model": job.get("source_model", ""), "output_sha256": report["after"]["sha256"] if report and report.get("after") else None, "filename": job["filename"], "operation": job["operation"], "strength": job["strength"] if job["operation"] == "transcode" else None, "profile": job.get("profile"), "comparison_kind": job.get("comparison_kind"), "status": job["status"], "error": job.get("error"), "c2pa_before": report["before"]["c2pa"]["status"] if report else None, "c2pa_after": report["after"]["c2pa"]["status"] if report and report.get("after") else None, "quality": report.get("quality") if report else None, "assessment": report.get("assessments") if report else None})
        checks = [dict(obs, job_id=r["job_id"]) for r in reports
                  for obs in r.get("observations", []) if obs.get("source") == "platform_observation"]
        return {"platform_checks": checks, "study_id": study_id, "source_sha256": next(iter(hashes)) if len(hashes) == 1 else None, "rows": rows, "paired_observations": paired_observations(reports), "notes": ["Every comparison-set job starts from the original; a processing job records each sequential stage inside its own pipeline.", "Local processing profiles use research settings, not an exact Instagram implementation. Re-encoding alone can remove embedded credentials; compare measured inventories rather than assuming independent provenance and encoding factors.", "No aggregate success rate is calculated from multiple variants of one source. These are paired observations, not independent samples.", "Conflicting results are retained and flagged. Missing, inconclusive, or baseline-negative results are not successful removal trials.", "An external detected-to-not-detected pair records a scoped detector observation, not proof of universal watermark removal."]}

    @app.get("/api/jobs/{job_id}/study")
    def get_study(job_id: str):
        with LOCK:
            return study_data(job_id)

    @app.delete("/api/jobs/{job_id}")
    def delete_job(job_id: str):
        with LOCK:
            folder = folder_for(job_id)
            if jobs[job_id]["status"] in {"uploading", "queued", "running"} or jobs[job_id].get("detecting"):
                raise HTTPException(409, "Active jobs cannot be deleted")
            shutil.rmtree(folder)
            del jobs[job_id]
            return {"deleted": True}

    @app.post("/api/jobs/{job_id}/platform-checks")
    def record_platform_check(job_id: str, check: PlatformCheck):
        if check.result != "label_visible" and check.attribution != "unknown":
            raise HTTPException(400, "Only a visible label may have a stated attribution")
        if check.result == "label_visible" and not check.wording:
            raise HTTPException(400, "Transcribe the visible label")
        if check.observed_at > datetime.now(timezone.utc):
            raise HTTPException(400, "Observation time cannot be in the future")
        with LOCK:
            job, folder, report, asset, path = selected_asset(job_id, check.asset)
            if len(report["observations"]) >= 100:
                raise HTTPException(409, "Maximum 100 observations per job")
            verify_asset_hash(path, asset["sha256"])
            record = check.model_dump(mode="json")
            record.update(id=uuid.uuid4().hex, recorded_at=utcnow(),
                          observed_at=check.observed_at.astimezone(timezone.utc).isoformat(),
                          asset_sha256=asset["sha256"], source="platform_observation",
                          detector=check.platform, evidence_url="", scope="Visible platform label",
                          evidence_type="Manual platform check. Internal detector outcome unknown.")
            report["observations"].append(record)
            atomic_json(folder / "report.json", report)
            job["observation_count"] = len(report["observations"])
            save(job)
            return public(job)

    @app.post("/api/jobs/{job_id}/observations")
    def record_observation(job_id: str, observation: Observation):
        with LOCK:
            job, folder, report, asset, path = selected_asset(job_id, observation.asset)
            if observation.detector.strip().casefold() in {"tiktok", "instagram", "facebook", "threads", "meta"}:
                raise HTTPException(400, "Use the platform label form for platform observations")
            if observation.evidence_url and not observation.evidence_url.startswith(("https://", "http://")):
                raise HTTPException(400, "Evidence URL must begin with http:// or https://")
            if len(report["observations"]) >= 100:
                raise HTTPException(409, "Maximum 100 observations per job")
            verify_asset_hash(path, asset["sha256"])
            record = observation.model_dump()
            record.update(id=uuid.uuid4().hex, recorded_at=utcnow(), asset_sha256=asset["sha256"], source="manual", evidence_type="User-recorded external observation; not independently verified")
            report["observations"].append(record)
            atomic_json(folder / "report.json", report)
            job["observation_count"] = len(report["observations"])
            save(job)
            return public(job)

    def selected_asset(job_id, asset):
        folder = folder_for(job_id)
        job = jobs[job_id]
        if job["status"] != "completed":
            raise HTTPException(409, "A completed report is required")
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        details = report["before" if asset == "original" else "after"]
        if details is None:
            raise HTTPException(400, "This job has no output asset")
        path = folder / job["input_file" if asset == "original" else "output_file"]
        return job, folder, report, details, path

    def verify_asset_hash(path, expected):
        try:
            actual = digest(path)
        except OSError as exc:
            raise HTTPException(409, "Stored asset is unavailable; evidence was not saved") from exc
        if actual != expected:
            raise HTTPException(409, "Stored asset no longer matches its report hash")

    def append_evidence(job_id, asset, record):
        job, folder, report, details, path = selected_asset(job_id, asset)
        if len(report["observations"]) >= 100:
            raise HTTPException(409, "Maximum 100 observations per job")
        verify_asset_hash(path, details["sha256"])
        record.update(id=uuid.uuid4().hex, asset=asset, recorded_at=utcnow(), notes=record.get("scope", ""), evidence_url="")
        report["observations"].append(record)
        atomic_json(folder / "report.json", report)
        job["observation_count"] = len(report["observations"])
        save(job)
        return public(job)

    @app.post("/api/jobs/{job_id}/evidence")
    def import_evidence(job_id: str, data: EvidenceImport):
        with LOCK:
            _, _, _, details, _ = selected_asset(job_id, data.asset)
            try:
                record = parse_evidence(data.evidence, details["sha256"])
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            record.update(source="imported_evidence", evidence_type="User-imported evidence; hash binding checked, detector execution and response authenticity not independently verified")
            return append_evidence(job_id, data.asset, record)

    @app.post("/api/jobs/{job_id}/detect")
    def detect_asset(job_id: str, data: AssetChoice):
        if not detector_slot.acquire(blocking=False):
            raise HTTPException(429, "A local detector is already running")
        try:
            with LOCK:
                job, folder, report, details, path = selected_asset(job_id, data.asset)
                if len(report["observations"]) >= 100:
                    raise HTTPException(409, "Maximum 100 observations per job")
                if len(report.get("detector_attempts", [])) >= 100:
                    raise HTTPException(409, "Maximum 100 detector attempts per job")
                if not capabilities(detector_config)["local"]["configured"]:
                    raise HTTPException(503, "No usable local detector is configured. See DETECTOR_SETUP.md.")
                job["detecting"] = True
                attempt_id = uuid.uuid4().hex
                report.setdefault("detector_attempts", []).append({"id": attempt_id, "asset": data.asset, "asset_sha256": details["sha256"], "started_at": utcnow(), "status": "running"})
                atomic_json(folder / "report.json", report)
                save(job)
            try:
                record = run_local(detector_config, path, details, root.parent / "detector-work")
            except (OSError, ValueError) as exc:
                with LOCK:
                    latest = json.loads((folder / "report.json").read_text(encoding="utf-8"))
                    attempt = next(a for a in latest["detector_attempts"] if a["id"] == attempt_id)
                    attempt.update(status="failed", finished_at=utcnow(), error=str(exc)[:2000])
                    atomic_json(folder / "report.json", latest)
                raise HTTPException(422, str(exc)) from exc
            with LOCK:
                latest = json.loads((folder / "report.json").read_text(encoding="utf-8"))
                attempt = next(a for a in latest["detector_attempts"] if a["id"] == attempt_id)
                attempt.update(status="completed", finished_at=utcnow(), detector=record["detector"], detector_version=record["detector_version"])
                atomic_json(folder / "report.json", latest)
                record["attempt_id"] = attempt_id
                job["detecting"] = False
                return append_evidence(job_id, data.asset, record)
        finally:
            with LOCK:
                if job_id in jobs:
                    jobs[job_id]["detecting"] = False
                    save(jobs[job_id])
            detector_slot.release()

    def csv_report(report):
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        extra = ["detector_version", "scope", "source", "observed_at", "score", "threshold", "evidence_sha256", "platform", "surface", "disclosure", "attribution", "wording", "context"]
        writer.writerow(["job_id", "asset", "sha256", "detector", "result", "recorded_at", "notes", "evidence_url", *extra])
        for item in report.get("observations", []):
            values = [report["job_id"], item["asset"], item["asset_sha256"], item["detector"], item["result"], item["recorded_at"], item["notes"], item["evidence_url"]]
            values.extend("" if item.get(key) is None else str(item[key]) for key in extra)
            writer.writerow(["'" + v if v.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else v for v in values])
        return buffer.getvalue()

    @app.get("/api/jobs/{job_id}/files/{asset}")
    def download(job_id: str, asset: Literal["original", "output", "report", "bundle", "csv", "study", "client", "stripped"]):
        with LOCK:
            folder = folder_for(job_id)
            job = jobs[job_id]
            if job["status"] != "completed":
                raise HTTPException(409, "Downloads are available after successful completion")
            report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
            if asset == "study":
                return JSONResponse(study_data(job_id), headers={"Content-Disposition": 'attachment; filename="comparison-study.json"'})
            if asset in {"client", "stripped"}:
                stage = next((s for s in report.get("pipeline", {}).get("stages", []) if s["id"] == asset), None)
                if not stage:
                    raise HTTPException(404, "This experiment has no such intermediate asset")
                name = stage["inspection"]["name"]
                path = folder / name
                if Path(name).name != name or path.is_symlink() or path.resolve().parent != folder.resolve() or not path.is_file():
                    raise HTTPException(404, "Intermediate asset is unavailable")
                return FileResponse(path, filename=asset + "_" + Path(job["filename"]).stem + path.suffix)
            if asset in {"original", "output"}:
                name = job["input_file" if asset == "original" else "output_file"]
                if not name:
                    raise HTTPException(404, "No output asset for an inspection job")
                path = folder / name
                return FileResponse(path, filename=("original_" + job["filename"]) if asset == "original" else ("research_" + Path(job["filename"]).stem + path.suffix))
            if asset == "csv":
                return Response(csv_report(report), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="observations.csv"'})
            if asset == "report":
                return FileResponse(folder / "report.json", filename="report.json", media_type="application/json")
            # The research bundle deliberately contains evidence and instructions, not large media.
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("report.json", json.dumps(report, indent=2, ensure_ascii=True))
                archive.writestr("observations.csv", csv_report(report))
                archive.writestr("comparison-study.json", json.dumps(study_data(job_id), indent=2, ensure_ascii=True))
                archive.writestr("README.txt", "Media files are downloaded separately. Match them to SHA-256 hashes in report.json. The report contains measured local results and separately attributed manual observations; no SynthID removal or TikTok pass claim is made.\n")
                archive.write(APP_DIR / "docs" / "REFERENCES.md", "REFERENCES.md")
                archive.write(APP_DIR / "docs" / "THESIS_NOTES.md", "THESIS_NOTES.md")
                archive.write(APP_DIR / "RESEARCH_GUIDE.md", "RESEARCH_GUIDE.md")
                archive.write(APP_DIR / "DETECTOR_ACCESS.md", "DETECTOR_ACCESS.md")
                if report.get("operation") == "verified_video":
                    archive.write(APP_DIR / "docs" / "VERIFIED_VIDEO.md", "VERIFIED_VIDEO.md")
                if report.get("pipeline"):
                    archive.write(APP_DIR / "PLATFORM_PROCESSING.md", "PLATFORM_PROCESSING.md")
            return Response(buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="experiment_{job_id[:8]}.zip"'})

    return app


def main():
    parser = argparse.ArgumentParser(description="Run Provenance Lab locally")
    parser.add_argument("--port", type=int, help="Require a specific port; by default choose an available loopback port")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    os.chdir(APP_DIR)
    root = Path(os.environ.get("LAB_DATA_DIR", APP_DIR / "workspace" / "jobs")).resolve()
    connection_file = root / "server.json"
    try:
        with workspace_lease(root):
            with reserve_loopback_port(args.port) as listener:
                port = listener.getsockname()[1]
                url = f"http://127.0.0.1:{port}"
                atomic_json(connection_file, {"url": url, "version": VERSION, "pid": os.getpid()})
                application = create_app(root)
                if not args.no_browser:
                    timer = threading.Timer(1.5, webbrowser.open, args=(url,))
                    timer.daemon = True
                    timer.start()
                print(f"Provenance Lab {VERSION} - {url}\nKeep this window open. Press Ctrl+C to stop.", flush=True)
                uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=port, proxy_headers=False, log_level="info")).run(sockets=[listener])
    except WorkspaceInUse:
        try:
            url = json.loads(connection_file.read_text(encoding="utf-8"))["url"]
            if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", url):
                raise ValueError("Invalid saved local address")
            print(f"This workspace is already running at {url}. Reusing the existing server.", flush=True)
            if not args.no_browser:
                webbrowser.open(url)
        except (OSError, ValueError, KeyError):
            parser.exit(1, "This workspace is already running. Use its existing window.\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
