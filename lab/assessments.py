"""Narrow experimental conclusions; never infer invisible watermark absence."""


def assess(before, after, verification):
    if after is None:
        return {"embedded_c2pa": {"status": "baseline_only", "detail": "No derivative to compare"}, "synthid": {"status": "not_tested"}, "tiktok": {"status": "not_tested"}}
    a, b = before["c2pa"]["status"], after["c2pa"]["status"]
    if a == "present" and b == "not_found":
        status, detail = "embedded_manifest_removed", "The offline SDK parsed embedded credentials in the original and found none in the derivative. This does not establish absence of recoverable provenance."
    elif b == "present":
        status, detail = "still_present", "Embedded credentials are still present in the derivative; inspect validation separately."
    elif a in {"error", "unavailable"} or b in {"error", "unavailable"}:
        status, detail = "inconclusive", "At least one credential inspection failed or was unavailable."
    else:
        status, detail = "no_positive_baseline", "No embedded credential was found in the original; this is not a successful removal trial."
    def fields(scan):
        return {(t["scope"], t["key"], t["value"]) for t in scan["metadata"]}
    old, new = fields(before), fields(after)
    return {"embedded_c2pa": {"status": status, "detail": detail, "before_validation": before["c2pa"].get("validation_state")}, "metadata": {"status": "compared", "removed_or_changed_fields": len(old - new), "added_or_changed_fields": len(new - old), "remaining_reported_fields": len(new), "scope": "Only fields exposed by the local parsers"}, "media_preservation": verification, "synthid": {"status": "not_tested", "detail": "Use independent, hash-bound detector evidence; no conclusion follows from metadata or image quality."}, "tiktok": {"status": "not_tested", "detail": "Platform labeling requires an actual observed post; local file transformations do not predict it."}}
