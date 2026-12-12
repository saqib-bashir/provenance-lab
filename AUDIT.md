# Audit of the supplied video-toolkit

Reviewed 21 September 2026. Scope: the supplied legacy `video-toolkit` project.
The original was inspected without modification. The replacement is a local
research product; it must not describe metadata absence as a successful TikTok
test or claim unmeasured removal of an invisible watermark.

## Priority findings

| Priority | Original location | Finding and correction |
| --- | --- | --- |
| Critical | `processor/bmff.py:109–168` | Substring searches run across entire ancestor and media payloads, then zero the entire matching box. Synthetic checks reproduced deletion of `moov` containing a nested `c2pa` string and `mdat` containing `TikTok`. Same-length replacement preserves offsets but destroys indexes or media. Use recognized box types/UUIDs at known structural paths; never classify compressed payload by a text match. |
| Critical | `app.py:128–129`, repeated at 150, 198, 246, 295, 356 | Uploaded filenames are joined directly to the upload directory. Windows absolute paths and `..` escape it, enabling file overwrite. Use server-generated job paths, separate display filenames, size limits and validated media types. |
| High | `processor/bmff.py:10` | Hardcoded C2PA BMFF UUID is incorrect. The specification defines `d8fec3d6-1b0e-483c-9297-5828877ec481`. Preserve media layout and support 64-bit extended sizes. |
| High | `processor/metadata.py:103–106,134–156`; `static/index.html:514,534,598,631` | Probe failure is converted into no tags; unavailable/erroring C2PA validation becomes `has_c2pa=False`; UI displays No/Removed/Clean. Keep unavailable/error/not found/present/invalid separate and never infer removal from a failed inspection. |
| High | `processor/pipeline.py:78–85`; `processor/metadata.py:159–165` | A same-stem arbitrary `.json` is labelled a provenance sidecar and moved out of the original directory by default. This mutates research evidence and can overwrite an earlier backup. Preserve original inputs and all adjacent files; create isolated output copies. |
| High | `processor/visible/remove.py:101–111,157–163` | All video frames and several transformed copies are held in RAM. A failed audio mux silently substitutes the no-audio intermediate and reports success. Use bounded streaming, timeouts and explicit failures; verify final streams/duration before publication. |
| High | `processor/visible/detect.py:87–99`; `processor/visible/remove.py:182–187` | Generic auto detection always chooses a region for three or more frames, even zero-edge blank footage; failure falls back to a Kling location. Seedance similarly falls back to a guessed badge. This damages content without evidence. Return uncertain/no candidate, never silently edit a default region. |
| High | `processor/tiktok.py:134–143`; `processor/seedance.py:104–113` | Any C2PA manifest is attributed to TikTok and Seedance, irrespective of signer or claims. Confirmed with empty tag lists and generic C2PA. Report actual credential evidence separately from unverified source hints. |
| High | `processor/fingerprint.py:49–60`; `processor/synthid.py:201–204` | Generic filters are named SynthID targeting without a detector or measured benchmark. They cannot certify detection/removal. Separate experimental transformations from observed authorized detector results. |
| Medium | `processor/pipeline.py:57–73`; `processor/synthid.py:74–85,90–105,158–163` | C2PA is stripped whenever either metadata checkbox is enabled, remux always removes metadata even when disabled, and light/standard apply SynthID filters even if disabled. Honor independent controls; report exact transformations. |
| Medium | `processor/fingerprint.py:24–27` | `asetrate=48000*...` assumes source audio is 48 kHz. A 44.1 kHz source suffers a much larger speed/pitch change than stated, and timestamps can diverge. Remove speculative fingerprint controls or measure source rates and audiovisual timing. |
| Medium | `processor/full_pipeline.py:40–92` | The final report reuses a scan of the intermediate provenance output, not the delivered watermark-edited file. Final output may reintroduce encoder metadata; claimed losslessness describes only stage one. Inspect and measure the actual artifact. |
| Medium | `processor/visible/remove.py:219–223` | Crop always removes a bottom strip regardless of detected region position. Fixed/temporally repeated overlays also survive temporal median fill. Do not imply reliable removal or use an unverified region. |
| Medium | `app.py` upload endpoints, `processor/synthid.py:37–42` | Entire uploads are read into memory; CPU/subprocess work blocks async request handlers; subprocesses have no timeouts or job limits. Add bounded uploads and job execution, explicit failure states, dependency health checks and cleanup. |
| Medium | `requirements.txt`, `start.bat` | Unbounded dependency versions are installed on every launch; there are no shipped tests, reproducible environment, readme or image pipeline. Pin a tested runtime, provide setup/start checks and a documented acceptance suite. |

## Verification and scope

The two destructive BMFF cases, generic C2PA source misattribution, and unsafe
Windows path joins were reproduced using synthetic bytes/read-only functions.
The audit did not upload content to TikTok or test a private SynthID detector.
The supplied code contains no TikTok pass/fail API and no SynthID detector.

The replacement structural editor streams data, uses a temporary output,
refuses source overwrite, rejects truncated containers, validates PNG CRCs,
preserves JPEG compressed scans and color chunks, adjusts WebP container flags,
and neutralizes only recognized BMFF metadata boxes without relocating media.
Unknown/private metadata and codec headers can remain. Editing metadata can
affect orientation, chapters or presentation; this is reported rather than hidden.

Authoritative format references:

- [C2PA 2.4 technical specification](https://spec.c2pa.org/specifications/specifications/2.4/specs/C2PA_Specification.html)
- [WebP container specification](https://developers.google.com/speed/webp/docs/riff_container)

These standards describe credential/container structures, not platform detection
outcomes or universal watermark removal.
