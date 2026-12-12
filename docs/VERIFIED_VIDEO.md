# Verified video cleanup · method and scope

## Procedure

1. Select a file and record the exact source model if known. Generator names are annotations. Compatibility follows the container, codec and features of each file.
2. Select **Verified video cleanup**. Keep the application open during both full decodes. The same operation is available as the form value **verified_video** in the local jobs API.
3. Download the verified video, its original and the evidence bundle. Use the SHA-256 values to match files to the report. The bundle omits media.
4. Read the output credential status and residual metadata separately. A verifier error or unavailable SDK is inconclusive. Even a successful cleanup may leave identifying signals inside the copied data.

## What the program verifies

The original is scanned and hashed. FFmpeg copies non-cover video and audio tracks in input order without encoding them again. It creates a new container with automatic metadata and chapter copying disabled. A new muxer may generate its own fields. Subtitle, cover, data and attachment streams are omitted and listed by type and index. Keep the original if accessibility tracks or chapter navigation matter.

The application compares track count, codec, default tracks, video format, aspect ratio, color properties, selected display side data, audio layout and sample rate. Each retained stream has an encoded payload digest. The application also decodes both files with FFmpeg and hashes the raw video frames without autorotation and the audio blocks represented as 64-bit floating point PCM. It checks every mapped track, up to 16 tracks. Different stream interleaving is allowed.

The per-track decoded digest covers the ordered sequence of block sizes and SHA-256 hashes returned by framehash. The timing digest covers each presentation timestamp and duration converted to rational seconds. Frame or audio block counts, payload digests and timing digests must match. These checks describe the output of this decoder. They do not test every player, HDR display or auxiliary feature. Audio block boundaries can differ even for perceptually equivalent playback. A strict mismatch rejects the copy.

Verification uses a temporary frame ledger capped at 256 MiB. Temporary files are discarded after the operation. A failed decode, unsupported stream, changed source, residual parsed C2PA manifest or recognized source declaration, or mismatch blocks the download. The app does not silently re-encode to resolve an error. An unavailable or inconclusive C2PA inspection does not invalidate a separate media comparison.

## Thesis reporting

Record video and audio results by retained stream. Keep failures in the denominator and categorize them separately from a file with no credential at baseline. The media verification outcome does not test embedded pixel or audio watermarks, AI classifier scores, or decisions made by any platform. Preserve these as independent evidence channels. Report the installed FFmpeg version for reproducibility.

Implementation references are F1 and F2 in the [reference log](REFERENCES.md).
