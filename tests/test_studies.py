"""Pair comparisons only within matching evidence identities and measured scope."""
from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab.assessments import assess
from lab.studies import paired_observations


ORIGINAL = "1" * 64
OUTPUT = "2" * 64


def observation(asset_hash, result, **overrides):
    value = {
        "asset_sha256": asset_hash,
        "result": result,
        "detector": "Fixture detector",
        "detector_version": "1.0",
        "scope": "Image watermark test family A",
        "source": "local_detector",
    }
    value.update(overrides)
    return value


def report(observations, source=ORIGINAL, output=OUTPUT, job_id="test-job"):
    return {"job_id": job_id, "before": {"sha256": source}, "after": {"sha256": output} if output else None, "observations": observations}


@pytest.mark.parametrize("baseline,derivative,expected", [
    ("detected", "not_detected", "detected_to_not_detected"),
    ("detected", "detected", "detected_to_detected"),
    ("detected", "inconclusive", "inconclusive"),
    ("not_detected", "not_detected", "no_positive_baseline"),
    ("not_detected", "detected", "no_positive_baseline"),
    ("inconclusive", "not_detected", "no_positive_baseline"),
    ("not_tested", "not_detected", "missing_pair"),
    ("detected", "not_tested", "missing_pair"),
])
def test_paired_outcome_requires_a_positive_measured_baseline(baseline, derivative, expected):
    rows = paired_observations([report([observation(ORIGINAL, baseline), observation(OUTPUT, derivative)])])
    assert len(rows) == 1
    assert rows[0]["outcome"] == expected


@pytest.mark.parametrize("only_hash", [ORIGINAL, OUTPUT])
def test_missing_pair_is_not_a_success(only_hash):
    rows = paired_observations([report([observation(only_hash, "not_detected")])])
    assert len(rows) == 1
    assert rows[0]["outcome"] == "missing_pair"


@pytest.mark.parametrize("conflict_hash", [ORIGINAL, OUTPUT])
def test_conflicts_do_not_select_a_convenient_negative(conflict_hash):
    observations = [observation(ORIGINAL, "detected"), observation(OUTPUT, "not_detected")]
    observations.append(observation(conflict_hash, "not_detected" if conflict_hash == ORIGINAL else "detected"))
    rows = paired_observations([report(observations)])
    assert rows[0]["outcome"] == "conflicting_observations"
    field = "original_results" if conflict_hash == ORIGINAL else "output_results"
    assert rows[0][field] == ["detected", "not_detected"]
    assert paired_observations([report(list(reversed(observations)))])[0]["outcome"] == "conflicting_observations"


@pytest.mark.parametrize("identity,value", [
    ("detector", "Different detector"),
    ("detector_version", "2.0"),
    ("scope", "Different watermark family"),
    ("source", "imported_evidence"),
    ("source", "manual"),
])
def test_identity_version_scope_and_source_are_not_cross_paired(identity, value):
    rows = paired_observations([report([
        observation(ORIGINAL, "detected"),
        observation(OUTPUT, "not_detected", **{identity: value}),
    ])])
    assert len(rows) == 2
    assert {row["outcome"] for row in rows} == {"missing_pair"}


def test_different_thresholds_are_not_cross_paired():
    rows = paired_observations([report([
        observation(ORIGINAL, "detected", threshold=0.5),
        observation(OUTPUT, "not_detected", threshold=0.9),
    ])])
    assert len(rows) == 2
    assert {row["outcome"] for row in rows} == {"missing_pair"}


def test_identical_original_and_output_is_not_a_removal_trial():
    rows = paired_observations([report([observation(ORIGINAL, "detected")], output=ORIGINAL)])
    assert len(rows) == 1
    assert rows[0]["outcome"] == "identical_asset"


def test_same_output_from_different_sources_preserves_both_pairs():
    another_original = "5" * 64
    rows = paired_observations([
        report([observation(ORIGINAL, "detected"), observation(OUTPUT, "not_detected")], job_id="source-one"),
        report([observation(another_original, "not_detected")], source=another_original, job_id="source-two"),
    ])
    assert len(rows) == 2
    assert {row["original_sha256"]: row["outcome"] for row in rows} == {
        ORIGINAL: "detected_to_not_detected",
        another_original: "no_positive_baseline",
    }


def test_one_original_observation_is_reused_across_derivative_trials():
    other_output = "3" * 64
    reports = [
        report([observation(ORIGINAL, "detected"), observation(OUTPUT, "not_detected")], job_id="trial-one"),
        report([observation(other_output, "detected")], output=other_output, job_id="trial-two"),
    ]
    rows = paired_observations(reports)
    assert len(rows) == 2
    assert {row["job_id"]: row["outcome"] for row in rows} == {
        "trial-one": "detected_to_not_detected",
        "trial-two": "detected_to_detected",
    }
    assert all(row["original_observation_count"] == 1 for row in rows)


def test_identical_source_observation_repeats_do_not_multiply_trials():
    observations = [observation(ORIGINAL, "detected"), observation(ORIGINAL, "detected"), observation(OUTPUT, "not_detected")]
    rows = paired_observations([report(observations), report([], job_id="same-output-again")])
    assert len(rows) == 1
    assert rows[0]["original_observation_count"] == 2
    assert rows[0]["outcome"] == "detected_to_not_detected"


def test_unrelated_baseline_hash_is_not_reused():
    unrelated_source = "4" * 64
    rows = paired_observations([
        report([observation(unrelated_source, "detected")], source=unrelated_source, output=None, job_id="other-source"),
        report([observation(OUTPUT, "not_detected")]),
    ])
    assert len(rows) == 1
    assert rows[0]["outcome"] == "missing_pair"
    assert rows[0]["original_observation_count"] == 0


def test_baseline_only_report_does_not_invent_a_trial():
    assert paired_observations([report([observation(ORIGINAL, "detected")], output=None)]) == []
    assert paired_observations([report([])]) == []


def scan(c2pa_status, metadata=None):
    return {"c2pa": {"status": c2pa_status}, "metadata": metadata or []}


@pytest.mark.parametrize("before,after,expected", [
    ("present", "not_found", "embedded_manifest_removed"),
    ("present", "present", "still_present"),
    ("not_found", "not_found", "no_positive_baseline"),
    ("not_found", "present", "still_present"),
    ("error", "not_found", "inconclusive"),
    ("unavailable", "not_found", "inconclusive"),
    ("present", "error", "inconclusive"),
    ("present", "unavailable", "inconclusive"),
    ("error", "unavailable", "inconclusive"),
])
def test_embedded_credential_assessment_never_infers_invisible_removal(before, after, expected):
    result = assess(scan(before), scan(after), {"decoded": True})
    assert result["embedded_c2pa"]["status"] == expected
    assert result["synthid"]["status"] == "not_tested"
    assert result["tiktok"]["status"] == "not_tested"
    if expected == "embedded_manifest_removed":
        assert "does not establish absence of recoverable provenance" in result["embedded_c2pa"]["detail"]


def test_inspection_assessment_keeps_baseline_only():
    result = assess(scan("present"), None, {})
    assert result["embedded_c2pa"]["status"] == "baseline_only"
    assert result["synthid"]["status"] == "not_tested"
    assert result["tiktok"]["status"] == "not_tested"


def test_metadata_counts_have_narrow_parser_scope():
    before = scan("not_found", [{"scope": "EXIF", "key": "Software", "value": "A"}, {"scope": "image", "key": "mode", "value": "RGB"}])
    after = scan("not_found", [{"scope": "EXIF", "key": "Software", "value": "B"}, {"scope": "image", "key": "mode", "value": "RGB"}])
    result = assess(before, after, {"pixel_identical": True})
    assert result["metadata"]["removed_or_changed_fields"] == 1
    assert result["metadata"]["added_or_changed_fields"] == 1
    assert result["metadata"]["remaining_reported_fields"] == 2
    assert "Only fields exposed" in result["metadata"]["scope"]
    assert result["embedded_c2pa"]["status"] == "no_positive_baseline"


def test_legacy_platform_observations_never_count_as_detector_results():
    assert paired_observations([report([observation(ORIGINAL, "detected", source="manual", detector="TikTok"),
                                        observation(OUTPUT, "not_detected", source="manual", detector="TikTok")])]) == []


def test_source_declarations_ignore_unrelated_text_ingredients_and_invalid_xml():
    from lab.signals import image_source_types, source_declarations
    warnings = []
    assert image_source_types({"xmp": b"<!DOCTYPE x><x/>"}, warnings) == []
    assert warnings
    uri = "https://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia"
    packet = f'<d:DigitalSourceType xmlns:d="http://iptc.org/std/Iptc4xmpExt/2008-02-29/">{uri}</d:DigitalSourceType>'
    tags = image_source_types({"xmp": packet}, [])
    assert source_declarations(tags, {})[0]["meaning"] == "Generative edit declared"
    ingredient = {"assertions": [{"label": "c2pa.actions.v2", "data": {"actions": [{"digitalSourceType": uri}]}}]}
    store = {"active_manifest": "root", "manifests": {"root": {}, "ingredient": ingredient}}
    assert source_declarations([{"key": "comment", "value": uri}], {"manifest": store}) == []
