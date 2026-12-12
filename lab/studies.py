"""Paired records without selecting convenient results or false denominators."""
from collections import defaultdict


def paired_observations(reports):
    grouped = defaultdict(lambda: defaultdict(list))
    for report in reports:
        for obs in report.get("observations", []):
            # Legacy manual platform records used detector vocabulary. Retain them
            # in the underlying report but exclude them from detector transitions.
            if obs.get("source") == "platform_observation" or (
                obs.get("source", "manual") == "manual"
                and obs.get("detector", "").strip().casefold() in {"tiktok", "instagram", "facebook", "threads", "meta"}
            ):
                continue
            # A result from another version, scope, or evidence origin is not interchangeable.
            key = (obs.get("detector", ""), obs.get("detector_version", "unspecified"), obs.get("scope", "unspecified"), obs.get("source", "manual"), obs.get("threshold"))
            grouped[key][obs["asset_sha256"]].append(obs)
    rows = []
    seen = set()
    for report in reports:
        if not report.get("after"):
            continue
        source, output = report["before"]["sha256"], report["after"]["sha256"]
        for key, assets in grouped.items():
            if (source, output, key) in seen:
                continue
            seen.add((source, output, key))
            original = assets.get(source, [])
            derivative = assets.get(output, [])
            a = {x["result"] for x in original if x["result"] != "not_tested"}
            b = {x["result"] for x in derivative if x["result"] != "not_tested"}
            if source == output:
                outcome = "identical_asset"
            elif len(a) > 1 or len(b) > 1:
                outcome = "conflicting_observations"
            elif not a or not b:
                outcome = "missing_pair"
            elif a != {"detected"}:
                outcome = "no_positive_baseline"
            elif b == {"not_detected"}:
                outcome = "detected_to_not_detected"
            elif b == {"detected"}:
                outcome = "detected_to_detected"
            else:
                outcome = "inconclusive"
            rows.append({"job_id": report["job_id"], "detector": key[0], "detector_version": key[1], "scope": key[2], "source": key[3], "threshold": key[4], "original_sha256": source, "output_sha256": output, "original_results": sorted(a), "output_results": sorted(b), "outcome": outcome, "original_observation_count": len(original), "output_observation_count": len(derivative)})
    return rows
