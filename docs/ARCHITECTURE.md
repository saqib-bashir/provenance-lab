# Architecture

Provenance Lab is a single-user Python application with a self-contained browser
interface. Its unit of work is an experiment: one preserved upload, an operation,
optional derived assets, and a report separating inspection, quality, and
detector evidence.

## Components

| Component | Responsibility |
|---|---|
| [`app.py`](../app.py) | FastAPI routes, local-request guards, admission, scheduling/persistence, comparisons, evidence, and downloads |
| [`static/index.html`](../static/index.html) | Dashboard, uploads, polling, result/study views, and evidence forms; no frontend build or CDN |
| [`lab/launcher.py`](../lab/launcher.py) | Workspace process lease and loopback-port reservation |
| [`lab/engine.py`](../lab/engine.py) | Inspection, hashing, basic transformations, preservation checks, and report assembly |
| [`lab/containers.py`](../lab/containers.py) | Structural JPEG/PNG/WebP/BMFF metadata editing with container bounds checks |
| [`lab/c2pa_worker.py`](../lab/c2pa_worker.py) | Separate-process offline C2PA inspection and explicit result states |
| [`lab/processing.py`](../lab/processing.py) | Presets, geometry/stream planning, client/delivery encodes, and stage verification |
| [`lab/quality.py`](../lab/quality.py) | Image error metrics and bounded, aligned video-frame PSNR/SSIM |
| [`lab/assessments.py`](../lab/assessments.py) | Narrow provenance conclusions; no inferred watermark verdict |
| [`lab/detectors.py`](../lab/detectors.py) | Evidence schema/hash validation and optional trusted executable integration |
| [`lab/studies.py`](../lab/studies.py) | Compatible-observation pairing across retained study jobs |

```mermaid
flowchart LR
    UI[Browser dashboard] --> API[Loopback FastAPI server]
    API --> Store[Local job files and JSON]
    API --> Queue[Two media workers]
    Queue --> Engine[Inspection and transformation]
    Engine --> Media[Pillow and FFmpeg / ffprobe]
    Engine --> C2PA[Offline C2PA subprocess]
    Engine --> Metrics[Quality and assessments]
    API --> Evidence[Evidence validation]
    Evidence --> Detector[Optional trusted detector]
    API --> Export[Reports, studies, CSV and ZIP]
```

## Job lifecycle and storage

The launcher acquires an OS workspace lock and reserves the socket before
starting Uvicorn. A second launch against that workspace reuses the recorded
address. The supported launcher avoids concurrent servers writing the same store.

Uploads are checked for supported extensions, size, job capacity, and available
disk space. Processing jobs additionally estimate retained storage from preset
and duration. Work moves through `uploading` → `queued` → `running` → `completed`
or `failed`. Two media workers run behind an active-job limit of four; the UI
polls state.

The engine scans/hashes the source, creates a separate output when requested,
rescans, and enforces preservation checks. Metadata-copy images must retain
orientation-corrected decoded samples; metadata-copy videos must retain encoded
video/audio packet hashes. Processed video outputs are fully decoded.
Inspection-only video jobs read headers rather than fully decoding the video.
Required failures prevent successful completion and ordinary downloads.

Quality is measured separately. Unsupported alignment or a metric error is
recorded, never replaced with an invented score or watermark conclusion.

The default jobs root is `workspace/jobs`, overridable with `LAB_DATA_DIR`.
Each generated-ID directory contains `job.json`, the upload, and generated media.
Completed jobs also have `report.json`. JSON writes use temporary files and
replacement; an in-process reentrant lock coordinates shared state/report updates.

Comparison children can hard-link the same uploaded original, falling back to
copying. They never use a sibling's output as their input. Workspace originals
must remain immutable. Deleting one job does not delete another hard link to its
source data.

On restart, interrupted media jobs become failed and running detector attempts
become interrupted. Encoding does not resume from a durable queue. Older completed
reports remain readable when newer optional fields are absent. There is no
database, account service, automatic retention daemon, or app-level encryption.
Back up while the server is stopped; storage reservations are not an OS quota.

## Reports, comparisons, and stages

Reports retain source/output SHA-256, media descriptions, exposed metadata,
offline C2PA results, transforms, verification, quality, assessments, and
attributed observations, with schema/application version information.

A standard comparison set creates metadata-copy and low/medium/high compression
children. A processing set creates metadata-only, encoding-only, and
removal-then-encoding children for a preset. Repeated requests reuse existing
variants. Studies use currently retained jobs; deleting one changes the available
study evidence.

Processing reports record optional `stripped`, then `client`, then `delivery`
stages. Stages retain inspection, input/output hash linkage, and applicable
commands/checks. Delivery is the normal output; client and stripped files have
separate download routes. Encoding itself can remove credentials, so these
branches do not isolate metadata handling as an independent factor.

Evidence ZIPs contain reports, observation CSV, study JSON, and relevant guides.
They exclude media. Match separately downloaded assets to report hashes when
archiving a complete experiment.

## Evidence and trust boundaries

Built-in inspection has no SynthID image/video decoder or TikTok predictor.
Manual observations, imported JSON, and executed detector results retain their
distinct origins. Hash/schema/timestamp checks bind imported evidence to bytes;
they do not authenticate the response or certify detector accuracy. Its canonical
evidence digest is not a digital signature.

One configured detector runs at a time. It receives a private read-only copy with
before/after hash checks and bounded runtime/output. Success, failure, and
interruption are recorded. It still runs with the user's permissions and can use
the network or spawn processes. This is a trusted-program adapter, not an OS
sandbox. See [Detector setup](../DETECTOR_SETUP.md).

Studies pair compatible detector/version/scope/origin/threshold/source conditions.
Conflicts, absent or negative baselines, identical assets, and duplicate output
hashes remain explicit. Variants of one original are not independent trials.

The API rejects foreign hosts/origins, checks a per-launch mutation token,
validates job paths, and serves a nonce-protected script. Frontend assets and
requests stay on the local origin. C2PA disables remote-manifest/OCSP retrieval.
These controls do not authenticate users or sandbox native parsers; exposing the
port is outside the supported deployment model.

See [`tests/`](../tests) for executable contracts, [Validation](../VALIDATION.md)
for recorded acceptance, and [Security](../SECURITY.md) for operating boundaries.
Update regression tests and the relevant guide together when changing schemas,
formats, or dependencies.
