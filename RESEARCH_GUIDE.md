# Provenance Lab research guide

See the 2.3 field protocol in docs/THESIS_NOTES.md and the research source log in docs/REFERENCES.md. Exported bundles include both files at the archive root. Save visible labels under **Record a platform label check**. Use detector fields only for explicit external results.

Sources checked: **21 September 2026**. This guide supports experiments on media you own. It describes reproducible observations; it does not certify universal watermark removal or predict whether TikTok will label a clip.

Version 2.1 adds automatic comparison sets, image and sampled-video quality
metrics, local detector execution and strict evidence import. The newer
[detector access review](DETECTOR_ACCESS.md), checked 23 September 2026, covers
Google's private preview and ambiguous TikTok label fields. Read
[DETECTOR_SETUP.md](DETECTOR_SETUP.md) for the evidence schema and pairing rules.
The adapter is not a bundled watermark model; without one, local watermark
results stay untested. Quality scores do not substitute for detector outcomes.

Version 2.2 adds local client/delivery video encodes and matched processing
comparisons. Read [PLATFORM_PROCESSING.md](PLATFORM_PROCESSING.md) for preset
settings, retained intermediates and the limits of interpreting the combined
metadata-removal/encoding branch. The presets approximate broad processing
stages; they do not reproduce Instagram's proprietary pipeline.

## What the results can establish

Treat the following as separate measurements:

| Measurement | Evidence | Limit |
| --- | --- | --- |
| File metadata | Fields read from the tested file | Missing fields do not establish human origin or an absent pixel/audio watermark. |
| Embedded C2PA | Manifest parser and validation report | Embedded absence does not exclude an external or recoverable credential. |
| Signer trust | Validation against specified trust anchors | A parseable manifest is not automatically trusted. Offline validation cannot establish current online revocation status. |
| SynthID | An actual compatible detector response | This local tool does not supply Google's proprietary image/video decoder. An unchecked file has an unknown result. |
| TikTok label | An observed platform label, with time and context | A missing label does not establish that the platform detected nothing. |

C2PA credentials may be recovered after detachment through fingerprints or invisible watermarks. Embedded metadata removal therefore cannot establish irreversible removal of provenance. [C2PA FAQ](https://c2pa.org/faqs/)

SynthID is embedded in the media signal and is distinct from metadata. Google describes it as designed to withstand common image/video modifications. Generic compression is a robustness experiment, not a verified SynthID removal method. [Google DeepMind](https://deepmind.google/models/synthid/)

The local audit and experiment workflow does not automatically upload your media to third-party services. External detector checks are separate actions that you intentionally perform. Keep identifiable or unpublished research footage local unless you choose to share it with a named service. Software/dependency installation can require network access; that is separate from uploading experimental media.

## Build a useful Seedance 2.5 dataset

Seedance 2.5 is an official ByteDance model. BytePlus's 6 August 2026 launch article documents C2PA Content Credentials alongside visible watermarks, but that provider statement does not establish the exact contents of a particular reseller's export. [ByteDance model page](https://seed.bytedance.com/en/seedance2_5), [BytePlus announcement](https://www.byteplus.com/en/blog/dreamina-seedance2-5)

For each clip, retain the original downloaded bytes and generation receipt or job record. Record the provider, exact model identifier shown by that provider, generation/export time, settings, resolution, duration, audio availability, and any subsequent edits. Record source and output SHA-256 values. A filename containing “Seedance 2.5,” a manually entered model declaration, or an unverified metadata field is an attribution claim, not independent ground truth. A generation record strengthens source attribution; it still does not prove which watermark scheme is embedded.

No primary source reviewed establishes that Seedance 2.5 uses Google's SynthID. Do not equate a negative Google-only check with “Seedance not detected.” Maintain separate provider and watermark-scheme fields.

Start with a pilot of approximately 30 independently generated clips spanning the content types relevant to the thesis, plus independent controls. This is a practical workflow check, not a statistically justified final sample size. Vary subject matter, texture, lighting, motion, scene cuts, audio, and generation/export route deliberately. Avoid taking many segments from one video and counting them as independent generations. Predefine exclusions for corrupt files or unsupported formats before seeing detector outcomes.

Include these controls:

- **Unmodified source control:** every original file, audited and submitted to the same chosen detector alongside its derivatives.
- **Positive watermark control:** owned content that the relevant real detector detects before transformation. A Google-generated positive is useful for the Google SynthID channel; it does not validate a Seedance-specific detector.
- **Negative control:** owned camera-captured or deterministically rendered media with documented production history and no intentional watermark insertion. Its history supports the control designation; a missing metadata field does not.
- **C2PA control:** an original credentialed asset whose manifest can be parsed, with validation and trust status recorded separately. An absent-credential comparison helps test the parser's reporting.

## Run a paired experiment

1. Assign a stable sample ID and audit the original. Save its report and SHA-256. Confirm that the file plays or opens successfully, and record dimensions, duration, frame rate, streams, and visible marks. Keep the original unchanged.
2. Make an unchanged control copy. Its SHA-256 should match the original. If it does not, investigate the difference before treating it as the unchanged control.
3. Create one metadata-removal derivative using the tool. Audit it again. State exactly which fields and embedded credentials the parser finds afterward. Do not conclude that all metadata formats or external credentials are gone.
4. Create each compression derivative directly from the original, rather than chaining derivatives. Use the fixed levels below. Hold encoder, resolution, frame rate, pixel format, audio settings, and other parameters constant within an experiment, and save the actual command/settings used.
5. Audit every derivative and measure visible quality and playback success. Record file size, output format, dimensions, duration, and any dropped streams or changed orientation. Visible watermarks are not targeted by this workflow; review that they remain present where present in the original. Compression can change their appearance along with the rest of the picture.
6. Obtain independent detector observations for the original and derivatives when an appropriate detector is available. Bind every response to the exact submitted SHA-256, not just its filename. Never substitute a metadata scan for a pixel/audio detector response.

| Compression level | Video H.264 CRF | Still-image JPEG quality |
| --- | ---: | ---: |
| Low | 18 | 95 |
| Medium | 23 | 85 |
| High | 28 | 70 |

These are fixed experimental settings, not calibrated levels of equal distortion across formats. Record the encoder and version; JPEG quality scales can differ between implementations. Video settings can also change audio or container metadata. JPEG conversion cannot preserve image transparency or animation. Unsupported conversions should be excluded and documented rather than silently treated as equivalent.

“Metadata-removal derivative” names the intended intervention, not a guarantee of unchanged media. Verify preservation independently when the causal claim matters: compare decoded frames/pixels and audio against the source, in addition to container metadata. A remux may preserve encoded streams while changing container structure; an image save may re-encode pixels. If payload preservation was not established, record that limitation. A detector change after a transformation that both re-encodes and removes metadata cannot be attributed solely to metadata removal.

## Use an external SynthID check deliberately

Google currently documents SynthID verification in Gemini for a single image, video, or audio file at a time, **100 MB or less**, with **video duration under 90 seconds**. Gemini's SynthID channel currently recognizes Google AI content, despite other adopters of SynthID. Outcomes can be positive, negative, or unclear, and sufficiently altered content may fail to produce a detectable mark. [Gemini verification help](https://support.google.com/gemini/answer/16722517)

To collect an observation, intentionally sign in to Gemini, upload the specific file you selected, and ask whether it was created or edited by Google AI. Save the exact response and any reported visual/audio time intervals. Note the file hash, UTC time, service, account/region context if relevant, and the wording of the request. Classify a generic visual opinion separately from an explicit SynthID result. Keep the upload manual: this product does not automate Gemini, send media there, or claim a detector result on its behalf.

If the original exceeds a detector's limits, either record it as not tested or predefine a compliant sampling protocol. A resized or clipped sample is a new asset with a new hash; its result does not describe the entire untouched source. Record any quota or service failure as unavailable, not negative. Google's current help page also documents separate C2PA verification; preserve that result as a different evidence channel.

## Record evidence and analyze outcomes

Use one row per sample, variant, and detector observation. At minimum record:

`sample_id, source_sha256, tested_sha256, variant, transformation_settings, detector, detector_version_or_access_date, channel, result, observed_at_utc, evidence_path, notes`

Keep raw output or a screenshot alongside the row. Use `detected`, `not_detected`, `inconclusive`, `not_checked`, and `unavailable` as distinct values. For C2PA, also retain parse, validation, and trust status. Keep manually supplied evidence clearly identified as such. A recorded result must not silently overwrite conflicting evidence from another date or detector.

For each transformation, compare paired outcomes on the same source clips: detected-to-detected, detected-to-not-detected, not-detected-to-detected, and not-detected-to-not-detected. Report inconclusive/unavailable cases and denominators separately. A retention rate among baseline-positive files answers a different question from the detection rate across all generated clips; report which denominator you use.

For a thesis, predefine the precision or effect size you need and size the main study accordingly. Report confidence intervals around rates, rather than only percentages. Wilson or exact binomial intervals can describe a single proportion; changes between variants need an analysis that preserves pairing, such as an interval from resampling whole source clips. When several clips share a prompt or generation job, account for that clustering. Frames within one clip are not independent samples. Avoid drawing a universal claim from zero failures in a small pilot or selecting only successful examples after inspection.

Report image quality and detector behavior together. An apparent decrease in detection that accompanies unusable media does not establish a practical improvement. Repeatability also requires the tool versions, parameters, original hashes, exclusions, and raw detector evidence.

## What a TikTok observation means

TikTok describes a combination of its own detection models, C2PA, creator labels, and proprietary invisible-watermark experiments. Its support page says automatic labels may be applied when uploaded content has Content Credentials, and those automatic labels cannot be removed from a post. [TikTok transparency announcement](https://newsroom.tiktok.com/more-ways-to-spot-shape-and-understand-ai-content?lang=en), [TikTok AI-generated content help](https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content)

The answer to whether a specific Seedance 2.5 clip will “pass TikTok detection” is **unknown from this tool's local results**. If you independently conduct a platform study under an appropriate research protocol, record the uploaded file hash, account context, upload date, creator-label setting, upload path, observed label wording, and observation times. Creator disclosure and automatic labeling are different mechanisms. A creator-supplied AI label does not show that an automatic detector triggered; the lack of a visible automatic label does not show that no detection occurred. Label timing and platform behavior can change.

Keep platform observations descriptive: “No additional automatic label was visible at the recorded observation times” is supportable if observed. “The watermark was removed,” “TikTok cannot detect this,” or “this will pass future uploads” is not established by that observation. This application neither uploads to TikTok nor automates an evasion test.

## Offline C2PA scope

The official C2PA Python SDK documents the following configuration for offline reading:

```json
{
  "verify": {
    "remote_manifest_fetch": false,
    "ocsp_fetch": false
  }
}
```

This prevents the configured reader from fetching remote manifests and live OCSP responses. Retain signature/hash verification and report the offline limitations rather than disabling verification and calling the result trusted. The SDK supports per-reader `Context` settings. [Official C2PA Python settings documentation](https://github.com/contentauth/c2pa-python/blob/main/docs/context-settings.md)

Offline embedded inspection does not query cloud repositories for detached credentials. Remote recovery and current revocation status are outside that measurement. Record that scope in publications and exported reports.
