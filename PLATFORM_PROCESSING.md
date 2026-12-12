# Local platform-processing experiments

Verified sources: 24 September 2026.

The local processing presets create a client-style video encode followed by a
delivery-style encode. They let you study a repeatable sequence of transformations
on videos you own. Their settings are research choices. They are not an
implementation of Instagram's private processing recipe or its exact **Save to
gallery** behavior, and they do not predict whether TikTok will display an AI label.
SynthID is outside this experiment's scope.

All media processing in this workflow runs locally. The app does not upload the
video to Instagram, Meta, or TikTok, create posts, or obtain platform label results.
Any external platform observation must be performed deliberately by the researcher
and recorded separately against the exact file tested.

Meta documents a client stage that flattens a composition into an upload, followed
by server transcoding into different formats and bitrates. That supports the broad
two-stage design. Its discussion of previously discarded metadata concerns Dolby
Vision and ambient-viewing HDR metadata; it does not establish that Instagram
always removes C2PA, or what a particular gallery save contains.
[Meta's video-processing explanation](https://engineering.fb.com/2025/11/17/ios/enhancing-hdr-on-instagram-for-ios-with-dolby-vision/).

## Implemented presets

Every profile uses the same client stage followed by its selected delivery stage.
Values below are the requested encoder settings in `lab/processing.py`, not
measured Instagram settings or guaranteed output file bitrates.

| Stage / profile ID | Video + audio / container | Maximum short / long edge | Video target / maxrate | Rate-control buffer | Audio target |
| --- | --- | --- | --- | --- | --- |
| Client, all profiles | H.264 + AAC / MP4 | 1080 / 1920 px | 6000 / 8000 kbit/s | 12000 kbit | 192 kbit/s |
| Delivery, `mobile_720p` | H.264 + AAC / MP4 | 720 / 1280 px | 2500 / 3500 kbit/s | 5000 kbit | 128 kbit/s |
| Delivery, `mobile_1080p` | H.264 + AAC / MP4 | 1080 / 1920 px | 4500 / 6000 kbit/s | 9000 kbit | 192 kbit/s |
| Delivery, `vp9_720p` | VP9 + Opus / WebM | 720 / 1280 px | 1600 / 2400 kbit/s | 3200 kbit | 128 kbit/s |

Both encodes request **30 fps CFR**, 8-bit `yuv420p`, and a 60-frame GOP setting.
H.264 uses `libx264`, the `medium` preset, High profile, disabled scene-cut
keyframes, and fast-start MP4. VP9 uses `libvpx-vp9`, `deadline=good`,
`cpu-used=4`, and row multithreading. Exact options are retained in the report.

Only the first main playable video and first audio stream are selected. Audio,
when present, is re-encoded at 48 kHz; mono stays mono and more than two channels
are downmixed to stereo. No audio is added to silent input. Other streams,
attachments, subtitles, and chapters are omitted.

The fit uses Lanczos scaling without cropping or upscaling. Portrait and landscape
use the same short/long-edge bounds; smaller inputs stay smaller. Dimensions are
rounded down to even values, so the aspect ratio can change slightly. Supported
right-angle display rotation is applied, then cleared, and sample aspect ratio is
normalized to square pixels. Declared PQ/HLG HDR, BT.2020 primaries, interlacing,
and unsupported display transforms are rejected rather than silently converted.

## Run a controlled comparison

1. Preserve the original file and inspect its credentials, metadata, media streams,
   and SHA-256. The source-model field records your declaration; it does not verify
   the generator or model version.
2. After inspecting a video, open **Comparison set**, choose **Local processing
   preset (video only)**, and click **Create processing comparison**. Keep that
   preset fixed across a comparison.
3. The app creates three branches from the same original: metadata-removal copy,
   local encoding, and metadata removal followed by local encoding. With the
   inspected original as the unchanged control, these provide four comparison
   arms. Do not substitute different clips from the same model for matched source
   files. Requesting the same profile again reuses its comparison jobs.
4. Retain the report, final outputs, and intermediate files. Use their hashes to
   connect every observation to the bytes actually examined. A result for the
   original cannot be assigned to an intermediate or final output.
5. Review each branch's actual C2PA status, exposed tags, media properties, and
   decoding checks. An error or unavailable parser is not evidence of absence.
6. If you independently observe a platform post, record the tested file hash,
   post identifier, upload and observation times, relevant disclosure choices,
   and the label actually visible. Retain the raw observation. A missing visible
   label does not establish that no internal detection occurred.

For a single experiment instead, select **Social-platform processing (local)**
when uploading, choose a **Processing preset**, and set **Remove metadata before
client and delivery encoding** as required. Leave that choice unchanged across
replicate trials assigned to the same branch.

Repeat the paired comparison over independent source clips. Several variants of
one clip are repeated observations of that source, not independent samples. Keep
failed and ambiguous trials in the record. Preselect observation intervals; a
label outcome at one time may differ from a later observation. Testing removal
then encoding does not establish the result of the reverse order.

## Keep the evidence and intermediate media

After a successful job, **Local processing stages** shows the inspected stages.
Use **Download client encode** for `stage-01-client.mp4`. The removal-first branch
also offers **Download metadata-only stage** for `stage-00-stripped` with the source
extension. Download the final output separately as MP4 or WebM for its profile.
The evidence ZIP contains the report and guide, **not the media files**. Save the
media before deleting a job.

In `report.json`, `pipeline.settings` records the selected profile.
`pipeline.stages` records each stage's `input_sha256`, output
`inspection.sha256`, inspected metadata/C2PA/media properties, and `verification`.
Each encoding stage includes the exact FFmpeg argument array in `command`. The
optional removal stage records `metadata_transform` and, when it uses a remux,
its command. It verifies encoded video/audio packet preservation; both encoding
stages verify decoding, selected streams, codec, dimensions, reported frame rate,
audio format, and a 150 ms duration-change tolerance. Environment information
records the tool versions used.

Follow the hash chain from the original through the optional removal stage,
client stage, and delivery stage. A hash identifies a particular file; it is not
an authenticity certificate or a detector result. To record an intermediate's
observation in the app, download and inspect that intermediate as a separate job.
Do not attach its observation to the final output's hash.

## Interpret provenance and quality separately

The encoding-only branch can copy ordinary metadata fields that FFmpeg understands.
This does not preserve every private container structure, transfer a signed C2PA
manifest correctly, or create a new credential. The workflow has no C2PA signing
step. FFmpeg's metadata mapping controls tag copying, rather than credential
authentication. [FFmpeg metadata mapping](https://ffmpeg.org/ffmpeg.html#Advanced-options).

Re-encoding changes the media bound by an existing credential. C2PA hard bindings
identify the specific asset, rather than automatically validating every derived
encoding. Provenance may also remain discoverable elsewhere through supported
soft bindings. Therefore this comparison is **not an independent provenance-versus-
encoding factorial experiment**: the encoding branch itself can alter provenance.
Treat branch names as descriptions of operations and inspect the resulting files
instead of assuming their credential states.
[C2PA specification, section 9](https://spec.c2pa.org/specifications/specifications/2.4/specs/C2PA_Specification.html).

Constant-frame-rate conversion can duplicate or drop frames. Resizing, lossy
compression, audio conversion, and orientation normalization can also change the
media. These operations do not specifically identify or remove platform detector
signals. [FFmpeg frame-rate behavior](https://ffmpeg.org/ffmpeg.html#Advanced-options).

Quality results may be `not_comparable` when dimensions, frame counts, cadence,
durations, or sampled timestamps differ. That is an explicit alignment limitation,
not a failed encode and not a quality score of zero. Existing sampled PSNR/SSIM
measurements do not silently resize or realign the pair. They do not measure audio
quality, every frame, provenance removal, or the probability of a platform label.

If only the combined branch lacks a visible label, report that scoped observation.
Redundant signals, cumulative changes to one signal, and changes in the processing
path can all be compatible with such a pattern. The result does not identify
TikTok's internal architecture or guarantee that another upload will behave alike.
