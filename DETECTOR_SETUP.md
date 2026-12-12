# Local detector and evidence setup

No detector account or local watermark model is required to use inspection,
metadata copies, comparison sets, quality metrics and exports. Leave the detector
unconfigured when you do not have one. The app will say **Not tested**, and does
not interpret a missing detector as a negative result.

## Import an existing result

Open a completed experiment, expand **Import detector evidence (JSON)**, select
Original or Output, then insert the blank template. Replace it with an actual
result only when you have supporting evidence. The blank template says
`not_tested`; importing it does not perform a detection test.

The exact schema is:

```json
{
  "schema": "provenance-lab.detector.v1",
  "asset_sha256": "64 lowercase hexadecimal characters from the selected file",
  "detector": "Exact detector name",
  "detector_version": "Exact model and configuration version",
  "result": "inconclusive",
  "scope": "Watermark scheme, supported providers, and relevant test conditions",
  "observed_at": "2026-09-24T00:00:00Z",
  "raw_response": {"preserve": "the actual response and its interpretation"},
  "score": 0.4,
  "threshold": 0.5
}
```

`score` and `threshold` are optional finite numbers. Do not invent them for a
service that returns only a categorical result. Valid results are `detected`,
`not_detected`, `inconclusive`, and `not_tested`. A generic classifier's score is
not a watermark-decoder result; the detector name and scope must say what it
measures. Timestamps require a timezone and cannot be more than five minutes in
the future. Extra top-level fields, wrong hashes, non-finite numbers and evidence
larger than 512 KB are rejected. The UI limits pasted text to 250,000 characters.

Imported evidence is explicitly attributed as user supplied. Hash matching does
not authenticate the service response or establish detector accuracy. Raw
responses and all scientific fields are retained in the JSON; CSV includes
identity, version, scope, source, timestamp, score, threshold and evidence hash.

`evidence_sha256` hashes the normalized schema fields, including null optional
fields, as UTF-8 JSON with sorted keys, compact separators and ASCII escaping.
To reproduce it, select the fields in the schema above from the saved record
(both optional fields are present), then use Python:

```python
hashlib.sha256(json.dumps(fields, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("utf-8")).hexdigest()
```

Application-added fields such as `id`, `source`, `recorded_at`, `attempt_id`,
`notes`, `evidence_type` and the hash itself are outside this evidence hash.
This is a reproducibility digest, not a digital signature.

## Configure a detector you already possess

1. Copy `detector.example.json` to `workspace/detector.json`.
2. Set `enabled` to `true`, name/version/scope to the detector's actual contract,
   and `media_types` to the supported values (`image` and/or `video`).
3. Set `command` to an argument array. The first item must be an existing absolute
   executable path (`.exe` on Windows). For a Python wrapper, use its Python
   executable followed by the absolute wrapper path. No shell is invoked.
4. Keep `{input}` in an argument; it is replaced with a private copy of the asset.
   `{sha256}` is replaced with its expected hash. Quote paths as JSON strings,
   without adding shell quote characters inside those strings.
5. Click **Refresh status**. After validation, **Run local detector** is enabled
   for supported assets. Configuration is read again on each run.

The executable must print exactly one schema-compliant JSON object to stdout.
Its detector name, version and scope must match the configuration. Progress logs
belong on stderr. If several thresholds/configurations are available, identify
the chosen configuration in the version/scope and return the actual threshold.

One detector runs at a time. Runtime defaults to 120 seconds and is configurable
from 1 to 300 seconds. Stdout is capped at 512 KB, stderr at 64 KB. Nonzero exit,
timeout, invalid JSON, changed input, identity mismatch or wrong hash is a failed
attempt, never `not_detected`. Input is a separate read-only copy, verified by
SHA-256 before and after execution. Successful evidence, failed attempts and
interrupted attempts are retained in the report. There are at most 100 detector
attempts and 100 observations per experiment.

The adapter is a trusted-program integration, not an operating-system sandbox.
Only configure software you trust to run under your Windows account. It can
have its own network behavior or spawn child processes; the app does not certify
its accuracy or enforce network isolation. The supplied configuration is
disabled and invokes no detector or service.

If `LAB_DATA_DIR` relocates the jobs directory, place `detector.json` in that
directory's parent. The app does not install weights, obtain access credentials,
or turn the public SynthID Text implementation into an image/video decoder.

## Comparison interpretation

A comparison set processes the same original into a metadata copy and three
compression variants. Duplicate clicks return the same set. To retry a failed
variant, delete that failed experiment and create the set again; the missing
variant is recreated. Wait for unrelated active jobs and leave four history slots
available when creating a complete set.

The study pairs results only when detector, version, scope, evidence source and
threshold all match. Missing results, negative or inconclusive baselines,
conflicting results and identical source/output bytes have explicit outcomes.
Duplicate output hashes are counted once per source and condition. Different
variants of one original are not independent samples; no success-rate statistic
is calculated. A `detected_to_not_detected` observation is scoped to that
detector and condition, not proof that a watermark has been universally removed.

Export **Comparison study JSON** for the set summary and paired evidence; export
each experiment's bundle for its raw report and observation details. The study
summary reflects jobs currently retained in the workspace. Deleted jobs are not
silently reconstructed. Media is downloaded separately and matched by SHA-256.
