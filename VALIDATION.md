# Version 2.4.0 validation — 13 December 2026

Windows, Python 3.13, FFmpeg 7.1. The local run passed 205 tests and four
subtests in 170.40 seconds with two existing test-client deprecation warnings.
A focused rerun checked that the evidence bundle also carries the verification
method and matching report. Headless Edge exercised synthetic MP4 upload, model
entry, verified cleanup, six-frame count, download and a 390-pixel viewport.

Synthetic H.264 samples covered MP4, M4V, MOV and MKV. A VP9 sample covered
WebM. Separate MP4 tests included AAC sound, two different audio tracks and
a subtitle, deliberate verification mismatch, and an ephemeral test-signed
credential. The signed MP4 changed from a parsed embedded credential to none
found by the offline SDK, with matching encoded, decoded and timing checks.
The certificate is untrusted by design. These fixtures do not establish the
presence or removal of any provider watermark or predict a platform decision.
These tests did not use actual generator exports or cover every codec combination.

An additional local matrix passed with 10-bit HEVC carrying BT.2020/PQ flags,
variable-frame-rate H.264, AV1 and WebM with VP9/Opus. The original WebM
remux shifted presentation by 7 ms and was rejected. Preserving source
timestamps fixed that case. The first hosted run also revealed a change
in FFmpeg 9.1 streamhash syntax. Both output layouts are supported. After
the compatibility fixes, 15 focused local tests passed, including the new
Opus and checksum cases. See GitHub Actions for the full hosted suite.

# Version 2.3.0 validation — 13 December 2026

The Windows Python 3.13 regression run passed 196 tests and four subtests in
108.23 seconds with two upstream test-client deprecation warnings. Coverage
includes test-signed JPEG, PNG, WebP and MP4, top-level versus opaque UUIDs,
PNG rebuilding from three image formats, source-type scoping, platform evidence
and hash mismatch handling. The inline JavaScript passed Node syntax checking.
These fixtures do not establish real GPT Image or Seedance watermark behavior,
a production classifier outcome, or a live social media upload.

# Build acceptance results

## Version 2.2.1 release checks — 24 November 2026

The full local suite passed: **188 tests and four subtests**, in 103.57 seconds,
using `python -m pytest tests -q -p no:cacheprovider`. The two upstream test-client
deprecation warnings described below remain. No test failed or was skipped.

Eight new regressions cover four EXIF-oriented PNG transparency cases and four
manual-observation cases where original/output bytes changed or the file was
missing. The release includes fresh-install and contributor/security/support
guides, architecture and citation metadata, issue/PR templates, and source-release
automation. The builder's isolation, deterministic output and tamper-detection
self-test passed locally. GitHub Actions is configured; no remote CI success is
claimed before the repository is published and its workflow runs.

The application UI and processing profiles are unchanged from the recorded 2.2
browser acceptance below. Version 2.2.1 adds automated regression evidence; it
does not add a new visual acceptance record.

## Version 2.2 baseline

Version 2.2 validated locally on 26 September 2026 with Windows, Python 3.13, FFmpeg 7.1,
c2pa-python 0.36.0 (native SDK 0.89.0), and Pillow 12.3.0.

## Automated tests

`python -m pytest tests -q -p no:cacheprovider`: **180 passed**, plus four
unittest subtests, in 87.94 seconds. Two upstream deprecation warnings concern the test client's
httpx/anyio adapters; no application test failed. `requirements-lock.txt` records
the complete tested Python environment, including the test tools.

Coverage includes:

- MP4 regression cases where the original tool erased `moov` or `mdat` because
  their contents happened to contain a provenance keyword.
- Exact C2PA UUID handling, malformed/truncated container rejection, extended
  BMFF sizes, image chunk checks, CRC failures and source-overwrite rejection.
- JPEG, PNG, WebP and MP4 files carrying real C2PA manifests, signed offline with
  ephemeral test certificates generated during each test. The certificates are
  deliberately untrusted; these fixtures do not establish trusted identity.
  Embedded credentials were present before removal and not found afterward.
- Image sample preservation, EXIF orientation normalization, progressive JPEG,
  animated-image rejection, MP4/MKV/WebM packet preservation, and lossy
  transformation parameters.
- Background jobs, filename traversal, origin/host/token checks, upload limits,
  corrupt uploads, error vs absence semantics, active-job deletion protection,
  original preservation, observations bound to hashes, CSV formula escaping,
  and ZIP/JSON/CSV export contents.
- Comparison-set source identity, duplicate creation, capacity rollback and
  preservation after deleting another job sharing the original.
- Detector schema/hash validation, normalized evidence digest reproduction,
  local subprocess timeout/exit/output limits, copied-input mutation rejection,
  configuration validation, result attribution and evidence-source spoof rejection.
- Detector concurrency, concurrent observation retention, failed-attempt logging,
  restart recovery and absence of negative conclusions on execution failure.
- Pairing by version/scope/threshold/source, conflicts, missing or negative
  baselines, identical assets and shared output hashes across source files.
- Image metrics, aligned sampled video quality, mismatched frame/timing rejection,
  missing frame-count handling and explicit quality scope.
- Cross-process workspace locking, lock release, occupied loopback ports and
  invalid explicit ports. A second live launch reused the existing server.
- Two-stage H.264/AAC and VP9/Opus processing, silent and mono inputs, 24/60 to
  30 fps conversion, portrait/landscape bounds and even-dimension rounding.
- Real right-angle rotation with anamorphic input, square-pixel output, genuine
  HDR-tagged input rejection, interlaced/unsupported geometry rejection,
  invalid profiles and unchanged originals on both success and failure.
- Direct encoding versus removal-first metadata inventories, intermediate hash
  chains and downloads, processing-set reuse, source mutation rejection,
  intermediate path containment and exported pipeline evidence.
- Profile-aware storage estimates for direct uploads and comparisons, active-job
  reservations, self-reservation exclusion, release on completion/failure,
  rejection cleanup and atomic comparison admission.

Tests use synthetic media and temporary local folders. No media is sent to a
third-party service by the suite. Test-only signing keys are ephemeral in memory.

## Existing-video smoke test

One 6.76 MB video from the supplied toolkit's uploads was processed into a
separate workspace copy. The source was never edited. Results:

| Measurement | Result |
|---|---|
| Embedded C2PA before | Present |
| Embedded C2PA after | Not found by offline SDK |
| Recognized metadata boxes neutralized | 2 |
| Reported metadata fields before / after | 10 / 9 |
| Encoded video and audio SHA-256 stream hashes | Identical |
| Duration delta | 0.0 seconds |
| Output full decode | Passed |
| Source SHA-256 after processing | Unchanged |

Remaining fields demonstrate why this product does not call the output free of
all provenance. The file's generating model was not independently established.

Version 2.1 also compared 12 matched samples from this video's 361 frames.
Every sample had SSIM 1.0 and infinite PSNR; sampled timestamps and color
metadata matched. The source SHA-256 was unchanged. This validates sampled
quality preservation, not invisible-watermark removal or unsampled audio quality.

Version 2.2 also processed this same 15.072-second, 720 x 1280, 24 fps video
through metadata removal, client encoding and 720p H.264 delivery encoding.
The original SHA-256 remained unchanged. The metadata-only intermediate retained
identical encoded video/audio packet hashes. Both encodes fully decoded and
retained audio, with reported 30 fps and unchanged dimensions. The final file
was 5,339,171 bytes; its duration differed by 0.010 seconds from the original.
C2PA was present in the original and not found in the three intermediates/output.
Quality was explicitly `not_comparable` because frame cadence changed.

## Browser acceptance

Tested the running local app through the Codex browser: dependency status,
file selection, metadata-copy submission, background completion, before/after
inventory, loaded previews for both assets, and a saved `not_tested` observation
with the source SHA-256. Browser console inspection returned no errors.
The synthetic PNG's metadata field count fell from two to zero while decoded
pixels remained identical. The test observation explicitly says no external
detector was contacted.

Version 2.1 browser acceptance additionally covered four-copy creation,
completion, study navigation, quality rendering, unavailable detector status,
blank evidence-template generation, import of explicitly labeled `not_tested`
test evidence and persistence after restarting the server. The metadata-copy
PSNR was infinite; JPEG low/medium/high PSNR values were approximately
51.856 / 50.044 / 46.141 dB on this synthetic image. Browser console errors: none.
Existing version 2.0 reports displayed missing quality as **Not recorded**.
No real local watermark model was available; executable integration tests used
explicit test fixtures, not a claimed detector.

Version 2.2 browser acceptance covered the new upload mode, the default 720p
preset, removal-first selection, completion, stage inventory and intermediate
download. A synthetic portrait clip changed from 1080 x 1920 at 60 fps to a
1080 x 1920 client encode at 30 fps, then 720 x 1280 delivery at 30 fps. AAC audio
remained present. The client-stage download event succeeded. Creating the three
processing comparison branches completed successfully, with profile labels and
a shared original hash shown in the study table. Existing history survived the
server restart. Stage layout was visually inspected; browser console errors: none.

## Not established by these tests

No actual SynthID detector or TikTok labeling test was run. No universal removal,
cross-model watermark detection, trusted signer identity, or platform pass/fail
claim follows from these results. HDR transcoding and animated-image workflows
are intentionally unsupported. Other private metadata can remain. See the
research guide for the external-observation study protocol.
