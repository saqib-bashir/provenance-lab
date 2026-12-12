"""Explicitly configured local detector processes and hash-bound evidence."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import stat
import subprocess
import threading
import uuid

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from typing import Any, Literal

SCHEMA = "provenance-lab.detector.v1"
MAX_EVIDENCE_BYTES = 512 * 1024


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    schema_id: Literal["provenance-lab.detector.v1"] = Field(alias="schema")
    asset_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    detector: str = Field(min_length=1, max_length=120)
    detector_version: str = Field(min_length=1, max_length=120)
    result: Literal["detected", "not_detected", "inconclusive", "not_tested"]
    scope: str = Field(min_length=1, max_length=2000)
    observed_at: datetime
    raw_response: dict[str, Any]
    score: float | None = None
    threshold: float | None = None

    @field_validator("detector", "detector_version", "scope")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Must not be blank")
        return value.strip()

    @field_validator("score", "threshold")
    @classmethod
    def finite(cls, value):
        if value is not None and not math.isfinite(value):
            raise ValueError("Scores and thresholds must be finite")
        return value

    @field_validator("observed_at")
    @classmethod
    def timestamp(cls, value):
        if value.tzinfo is None:
            raise ValueError("Observation timestamp must include a timezone")
        if value > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("Observation timestamp is in the future")
        return value


def parse_evidence(payload, expected_sha256):
    try:
        encoded = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode()
        if len(encoded) > MAX_EVIDENCE_BYTES:
            raise ValueError("Evidence exceeds 512 KB")
        evidence = Evidence.model_validate(payload)
    except (ValidationError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid detector evidence: " + str(exc)[:1800]) from exc
    if evidence.asset_sha256 != expected_sha256:
        raise ValueError("Evidence SHA-256 does not match the selected asset")
    result = evidence.model_dump(mode="json", by_alias=True)
    canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
    result["evidence_sha256"] = hashlib.sha256(canonical).hexdigest()
    result["evidence_hash_method"] = "SHA-256 of normalized schema fields, UTF-8 JSON, sorted keys, compact separators, ensure_ascii=true"
    return result


def load_config(path):
    path = Path(path)
    if not path.is_file():
        return None
    if path.stat().st_size > 16 * 1024:
        raise ValueError("Local detector configuration exceeds 16 KB")
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("Local detector configuration must be a JSON object")
    if config.get("enabled") is not True:
        return None
    for key in ("name", "version", "scope"):
        if not isinstance(config.get(key), str) or not config[key].strip():
            raise ValueError(f"Detector configuration needs {key}")
    command = config.get("command")
    if not isinstance(command, list) or not 1 <= len(command) <= 32 or not all(isinstance(a, str) and len(a) <= 4096 for a in command):
        raise ValueError("Detector command must be a bounded array of arguments")
    program = Path(command[0])
    if not program.is_absolute() or not program.is_file() or (os.name == "nt" and program.suffix.lower() != ".exe"):
        raise ValueError("Detector executable must be an existing absolute executable path")
    if not any("{input}" in argument for argument in command[1:]):
        raise ValueError("Detector command needs an {input} argument")
    if not isinstance(config.get("media_types"), list) or not config["media_types"] or any(not isinstance(t, str) or t not in {"image", "video"} for t in config["media_types"]):
        raise ValueError("media_types must list image and/or video")
    if config.get("execution") != "local":
        raise ValueError("Only execution=local detector configurations are supported")
    timeout = config.get("timeout_seconds", 120)
    if type(timeout) is not int or not 1 <= timeout <= 300:
        raise ValueError("Detector timeout must be 1–300 seconds")
    config["timeout_seconds"] = timeout
    return config


def capabilities(config_path):
    local = {"configured": False, "name": "No local watermark detector", "version": None, "media_types": [], "detail": "A proprietary SynthID image/video decoder is not bundled. Configure an authorized local executable to run real detector checks."}
    try:
        config = load_config(config_path)
        if config:
            local.update(configured=True, name=config["name"], version=config["version"], media_types=config["media_types"], scope=config["scope"], detail="Configured by this workstation's operator. Detector claims and validation are the operator's responsibility.")
    except (ValueError, OSError) as exc:
        local["detail"] = str(exc)
    return {"local": local, "google": {"status": "requires_access", "detail": "Google's AI Content Detection API is private preview. Gemini/Detector access and compatible media are needed for external SynthID checks; no request is sent here.", "url": "https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/ai-content-detection"}, "tiktok": {"status": "research_access_required", "detail": "TikTok Research API access can retrieve existing-post labels. It does not predict whether an unpublished file will receive a label.", "url": "https://developers.tiktok.com/docs/en/research-api-specs-query-videos"}}


def bounded_process(command, timeout, cwd):
    process = subprocess.Popen(command, cwd=cwd, shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    buffers = [bytearray(), bytearray()]
    overflow = threading.Event()

    def drain(stream, index, limit):
        try:
            while chunk := stream.read(8192):
                available = limit - len(buffers[index])
                buffers[index].extend(chunk[:max(0, available)])
                if len(chunk) > available:
                    overflow.set()
                    process.kill()
                    break
        finally:
            stream.close()

    readers = [threading.Thread(target=drain, args=(process.stdout, 0, MAX_EVIDENCE_BYTES), daemon=True), threading.Thread(target=drain, args=(process.stderr, 1, 64 * 1024), daemon=True)]
    for reader in readers:
        reader.start()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        process.kill()
        process.wait(timeout=5)
        raise ValueError("Local detector timed out; no detection conclusion was recorded") from exc
    finally:
        for reader in readers:
            reader.join(timeout=5)
    if any(reader.is_alive() for reader in readers):
        raise ValueError("Local detector did not close its output streams")
    if overflow.is_set():
        raise ValueError("Local detector exceeded its output limit")
    if process.returncode:
        raise ValueError(f"Local detector exited with code {process.returncode}; no detection conclusion was recorded")
    try:
        return json.loads(bytes(buffers[0]))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Local detector must return one valid evidence JSON object") from exc


def run_local(config_path, path, asset, scratch_root):
    from .engine import digest
    config = load_config(config_path)
    if not config:
        raise ValueError("No local detector is configured")
    if asset["kind"] not in config["media_types"]:
        raise ValueError("Configured detector does not support this media type")
    if digest(path) != asset["sha256"]:
        raise ValueError("Asset bytes no longer match the recorded SHA-256")
    scratch_root = Path(scratch_root).resolve()
    scratch_root.mkdir(parents=True, exist_ok=True)
    scratch = scratch_root / uuid.uuid4().hex
    scratch.mkdir()
    copy = scratch / ("input" + Path(path).suffix)
    try:
        shutil.copyfile(path, copy)
        copy.chmod(stat.S_IREAD)
        command = [a.replace("{input}", str(copy)).replace("{sha256}", asset["sha256"]) for a in config["command"]]
        payload = bounded_process(command, config["timeout_seconds"], scratch)
        if digest(copy) != asset["sha256"] or digest(path) != asset["sha256"]:
            raise ValueError("Detector changed its input; result rejected")
        record = parse_evidence(payload, asset["sha256"])
        if record["detector"] != config["name"] or record["detector_version"] != config["version"] or record["scope"] != config["scope"]:
            raise ValueError("Detector identity/version/scope do not match its configured contract")
        record["source"] = "local_detector"
        record["evidence_type"] = "Executed configured local detector; process execution verified, model accuracy not independently certified"
        return record
    finally:
        if copy.exists():
            copy.chmod(stat.S_IREAD | stat.S_IWRITE)
        if scratch.resolve().parent == scratch_root and not scratch.is_symlink():
            shutil.rmtree(scratch)
