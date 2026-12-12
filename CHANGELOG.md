# Version 2.4.0 — 13 December 2026

- Add model-independent video container cleanup with SHA-256 checks on every retained encoded track, decoded video frame, audio block and presentation timeline.
- Report omitted streams, chapters, track counts and evidence in the user interface and JSON. Reject differences before releasing a copy.
- Add integration cases for five container types, signed media, two audio tracks, timed text and failed verification.

# Version 2.3.0 — 13 December 2026

- Add a verified still-image PNG rebuild and GPT Image 2.5 and 2.6 source suggestions.
- Read explicit source-type declarations from supported XMP, video tags and active C2PA actions. Neutralize the Adobe top-level MP4 XMP UUID in metadata copies.
- Separate timestamped platform label checks from detector pairs. Include check context, output hashes and a reference log in exports.
- Limit the picker to accepted file extensions. Reset manual forms when switching experiments.

# Version 2.2.1 — 24 November 2026

- Preserve transparency when normalizing EXIF-oriented palette, RGB and grayscale
  PNGs during metadata copying, with regression coverage for tRNS transparency.
- Verify stored asset bytes before accepting manual observations, matching the
  integrity guard on imported detector evidence. Changed or missing assets reject
  the observation without altering the report.
- Prepare the project for repository distribution with fresh-install instructions,
  contributor/security/support documentation, architecture and citation metadata,
  GitHub issue and pull-request templates, and automated checks.
- Add a source-release builder with an explicit file allowlist and SHA-256
  verification. Runtime workspaces, media, credentials and environments are excluded.
- Declare the test certificate dependency directly in development requirements.

# Version 2.2.0 — 27 September 2026

- Local two-stage video processing: a client H.264 encode followed by H.264
  720p, H.264 1080p or VP9/Opus 720p delivery, with optional metadata removal first.
- Processing comparison sets link metadata-only, encoding-only and combined
  branches to the same preserved original. Repeated requests reuse existing jobs.
- Each stage retains its inspected metadata, credentials, media properties,
  source/output hashes, exact encoder arguments and decoding checks. Intermediate
  media can be downloaded separately; evidence ZIPs include the processing guide.
- Output checks cover selected streams, codec, geometry, reported 30 fps cadence,
  audio format and duration. Source hashes are checked on success and failure.
- Profile-aware disk estimates and active-job reservations apply to direct
  uploads and comparison sets. Failed admission removes the partial upload.
- Portrait/landscape bounds, right-angle rotation, square-pixel normalization,
  silent input and mono/stereo handling are explicit. Unsupported HDR,
  interlacing and display transforms fail with an explanation.
- The interface distinguishes local research presets from proprietary platform
  processing. Neither this workflow nor a missing visible label establishes
  invisible-watermark removal or a future platform outcome.

# Version 2.1.0 — 24 September 2026

- Four-copy comparison sets from one preserved original, with idempotent creation,
  independent job progress and exportable study summaries.
- Image PSNR/MSE/MAE and changed-pixel measurements; bounded, aligned video samples
  with PSNR/SSIM and explicit unsupported-alignment results.
- Scoped C2PA removal assessments that require a positive readable baseline.
- Hash-bound evidence imports with timestamp/schema validation and reproducible
  canonical evidence digests; imported and executed results remain distinct.
- Operator-configured local detector execution with copied inputs, hash checks,
  output/time limits, one-at-a-time execution and persistent attempt records.
- Pairing accounts for detector version, scope, threshold and evidence origin;
  missing, conflicting, identical and baseline-negative cases remain explicit.
- CSV exports retain scientific conditions and evidence attribution. Bundles add
  comparison study data and detector access documentation.
- Launcher reserves a free loopback port and prevents concurrent servers writing
  the same workspace. Starting it again reopens the existing app.
- Existing 2.0 reports remain readable; unrecorded quality scores are labeled
  **Not recorded** rather than inferred or shown as pending.

No cloud detector or TikTok endpoint was called. There is still no bundled
SynthID image/video decoder, universal watermark remover, platform-label predictor,
HDR transcode workflow or animated-image support. These are explicit limits,
not silently treated as negative detection results.
