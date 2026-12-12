"""Local detector execution and hash-bound evidence must fail without false negatives."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab import detectors


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def owned_asset(tmp_path):
    payload = b"Owned local detector protocol fixture\n"
    path = tmp_path / "owned.png"
    path.write_bytes(payload)
    return path, {"kind": "image", "sha256": hash_bytes(payload)}, payload


def valid_evidence(asset_hash):
    return {
        "schema": detectors.SCHEMA,
        "asset_sha256": asset_hash,
        "detector": "Protocol fixture",
        "detector_version": "test-1",
        "result": "detected",
        "scope": "Synthetic test watermark; image only",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "raw_response": {"fixture": True},
        "score": 0.98,
        "threshold": 0.9,
    }


def configured_script(tmp_path, payload, body=None, **overrides):
    script = tmp_path / "local_detector.py"
    script.write_text(body if body is not None else "import json\nprint(json.dumps(" + repr(payload) + "))\n", encoding="utf-8")
    config = {
        "enabled": True,
        "name": "Protocol fixture",
        "version": "test-1",
        "scope": "Synthetic test watermark; image only",
        "command": [sys.executable, str(script), "{input}", "{sha256}"],
        "media_types": ["image"],
        "execution": "local",
        "timeout_seconds": 3,
    }
    config.update(overrides)
    config_path = tmp_path / "detector.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return config_path


def scratch_with_sentinel(tmp_path):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    sentinel = scratch / "unrelated.txt"
    sentinel.write_text("preserve unrelated work", encoding="utf-8")
    return scratch, sentinel


def assert_original_and_scratch_preserved(path, payload, scratch, sentinel):
    assert path.read_bytes() == payload
    assert sentinel.read_text(encoding="utf-8") == "preserve unrelated work"
    assert list(scratch.iterdir()) == [sentinel]


def test_local_detector_executes_on_copy_and_attributes_result(tmp_path, owned_asset):
    path, asset, original = owned_asset
    evidence = valid_evidence(asset["sha256"])
    body = (
        "import hashlib, json, pathlib, sys\n"
        "p = pathlib.Path(sys.argv[1])\n"
        "assert p.parent == pathlib.Path.cwd()\n"
        "assert p.name == 'input.png'\n"
        "assert hashlib.sha256(p.read_bytes()).hexdigest() == sys.argv[2]\n"
        "print(json.dumps(" + repr(evidence) + "))\n"
    )
    config_path = configured_script(tmp_path, evidence, body)
    scratch, sentinel = scratch_with_sentinel(tmp_path)
    record = detectors.run_local(config_path, path, asset, scratch)
    assert record["source"] == "local_detector"
    assert record["result"] == "detected"
    assert record["asset_sha256"] == asset["sha256"]
    assert record["detector_version"] == "test-1"
    assert "accuracy not independently certified" in record["evidence_type"]
    assert len(record["evidence_sha256"]) == 64
    assert_original_and_scratch_preserved(path, original, scratch, sentinel)


def test_no_detector_config_does_not_produce_negative(tmp_path, owned_asset):
    path, asset, _ = owned_asset
    missing = tmp_path / "missing.json"
    capability = detectors.capabilities(missing)
    assert capability["local"]["configured"] is False
    with pytest.raises(ValueError, match="No local detector"):
        detectors.run_local(missing, path, asset, tmp_path / "scratch")
    assert not (tmp_path / "scratch").exists()


def test_unsupported_kind_rejected_before_execution(tmp_path, owned_asset):
    path, asset, _ = owned_asset
    config = configured_script(tmp_path, valid_evidence(asset["sha256"]), media_types=["video"])
    with pytest.raises(ValueError, match="does not support"):
        detectors.run_local(config, path, asset, tmp_path / "scratch")
    assert not (tmp_path / "scratch").exists()


def test_changed_original_rejected_before_execution(tmp_path, owned_asset):
    path, asset, _ = owned_asset
    config = configured_script(tmp_path, valid_evidence(asset["sha256"]))
    path.write_bytes(b"file changed since initial inspection")
    with pytest.raises(ValueError, match="no longer match"):
        detectors.run_local(config, path, asset, tmp_path / "scratch")
    assert not (tmp_path / "scratch").exists()


@pytest.mark.parametrize("field,value", [
    ("asset_sha256", "f" * 64),
    ("detector", "Other detector"),
    ("detector_version", "test-2"),
    ("scope", "Different watermark family"),
])
def test_wrong_hash_identity_version_or_scope_rejected(tmp_path, owned_asset, field, value):
    path, asset, original = owned_asset
    evidence = valid_evidence(asset["sha256"])
    evidence[field] = value
    config = configured_script(tmp_path, evidence)
    scratch, sentinel = scratch_with_sentinel(tmp_path)
    with pytest.raises(ValueError, match="does not match|do not match"):
        detectors.run_local(config, path, asset, scratch)
    assert_original_and_scratch_preserved(path, original, scratch, sentinel)


@pytest.mark.parametrize("body,match", [
    ("import sys\nsys.exit(7)\n", "exited with code 7"),
    ("print('This is a description, not evidence JSON')\n", "valid evidence JSON"),
    ("print('{}')\nprint('{}')\n", "valid evidence JSON"),
    ("import sys\nsys.stdout.write('x' * (513 * 1024))\n", "output limit"),
    ("import sys\nsys.stderr.write('x' * (65 * 1024))\n", "output limit"),
    ("import time\ntime.sleep(5)\n", "timed out"),
])
def test_process_failures_do_not_record_negative_and_cleanup(tmp_path, owned_asset, body, match):
    path, asset, original = owned_asset
    config = configured_script(tmp_path, {}, body, timeout_seconds=1)
    scratch, sentinel = scratch_with_sentinel(tmp_path)
    with pytest.raises(ValueError, match=match):
        detectors.run_local(config, path, asset, scratch)
    assert_original_and_scratch_preserved(path, original, scratch, sentinel)


def test_detector_mutating_scratch_input_is_rejected(tmp_path, owned_asset):
    path, asset, original = owned_asset
    evidence = valid_evidence(asset["sha256"])
    body = (
        "import json, pathlib, stat, sys\n"
        "p = pathlib.Path(sys.argv[1])\n"
        "p.chmod(stat.S_IREAD | stat.S_IWRITE)\n"
        "p.write_bytes(b'mutated detector copy')\n"
        "print(json.dumps(" + repr(evidence) + "))\n"
    )
    config = configured_script(tmp_path, evidence, body)
    scratch, sentinel = scratch_with_sentinel(tmp_path)
    with pytest.raises(ValueError, match="changed its input"):
        detectors.run_local(config, path, asset, scratch)
    assert_original_and_scratch_preserved(path, original, scratch, sentinel)


def test_valid_import_binds_exact_hash_without_claiming_execution(owned_asset):
    _, asset, _ = owned_asset
    payload = valid_evidence(asset["sha256"])
    record = detectors.parse_evidence(payload, asset["sha256"])
    assert record["asset_sha256"] == asset["sha256"]
    assert record["schema"] == detectors.SCHEMA
    assert "source" not in record
    normalized = detectors.Evidence.model_validate(payload).model_dump(mode="json", by_alias=True)
    canonical = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()
    assert record["evidence_sha256"] == hashlib.sha256(canonical).hexdigest()
    assert record["evidence_hash_method"]


def test_import_hash_is_stable_across_object_key_order(owned_asset):
    _, asset, _ = owned_asset
    payload = valid_evidence(asset["sha256"])
    payload["raw_response"] = {"z": "last", "a": "first"}
    reordered = dict(reversed(list(payload.items())))
    reordered["raw_response"] = {"a": "first", "z": "last"}
    first = detectors.parse_evidence(payload, asset["sha256"])
    second = detectors.parse_evidence(reordered, asset["sha256"])
    assert first["evidence_sha256"] == second["evidence_sha256"]


@pytest.mark.parametrize("missing", ["schema", "asset_sha256", "detector_version", "observed_at", "scope", "raw_response"])
def test_import_required_fields_are_not_inferred(owned_asset, missing):
    _, asset, _ = owned_asset
    payload = valid_evidence(asset["sha256"])
    del payload[missing]
    with pytest.raises(ValueError):
        detectors.parse_evidence(payload, asset["sha256"])


@pytest.mark.parametrize("field,value", [
    ("schema", "other.schema"),
    ("asset_sha256", "0" * 64),
    ("detector_version", "   "),
    ("detector", "\t"),
    ("scope", "  "),
    ("observed_at", "2026-01-01T12:00:00"),
    ("result", "watermark_removed"),
    ("score", float("nan")),
    ("threshold", float("inf")),
    ("raw_response", {"score": float("nan")}),
    ("raw_response", []),
])
def test_import_malformed_or_ambiguous_evidence_rejected(owned_asset, field, value):
    _, asset, _ = owned_asset
    payload = valid_evidence(asset["sha256"])
    payload[field] = value
    with pytest.raises(ValueError):
        detectors.parse_evidence(payload, asset["sha256"])


def test_import_future_timestamp_rejected(owned_asset):
    _, asset, _ = owned_asset
    payload = valid_evidence(asset["sha256"])
    payload["observed_at"] = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="future"):
        detectors.parse_evidence(payload, asset["sha256"])


def test_import_cannot_claim_local_execution(owned_asset):
    _, asset, _ = owned_asset
    payload = valid_evidence(asset["sha256"])
    payload["source"] = "local_detector"
    with pytest.raises(ValueError):
        detectors.parse_evidence(payload, asset["sha256"])


def test_import_oversized_evidence_rejected(owned_asset):
    _, asset, _ = owned_asset
    payload = valid_evidence(asset["sha256"])
    payload["raw_response"] = {"text": "x" * detectors.MAX_EVIDENCE_BYTES}
    with pytest.raises(ValueError, match="512 KB"):
        detectors.parse_evidence(payload, asset["sha256"])


@pytest.mark.parametrize("result", ["not_tested", "inconclusive", "not_detected", "detected"])
def test_evidence_retains_distinct_results(owned_asset, result):
    _, asset, _ = owned_asset
    payload = valid_evidence(asset["sha256"])
    payload["result"] = result
    assert detectors.parse_evidence(payload, asset["sha256"])["result"] == result


@pytest.mark.parametrize("override", [
    {"execution": "remote"},
    {"media_types": ["audio"]},
    {"media_types": [{}]},
    {"timeout_seconds": 0},
    {"command": ["python", "script.py", "{input}"]},
    {"command": [sys.executable, "script.py"]},
])
def test_invalid_local_configuration_fails_closed(tmp_path, owned_asset, override):
    _, asset, _ = owned_asset
    config = configured_script(tmp_path, valid_evidence(asset["sha256"]), **override)
    with pytest.raises(ValueError):
        detectors.load_config(config)
    assert detectors.capabilities(config)["local"]["configured"] is False


def test_non_object_configuration_is_controlled_validation_failure(tmp_path):
    config = tmp_path / "detector.json"
    config.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        detectors.load_config(config)
    assert detectors.capabilities(config)["local"]["configured"] is False
