# Provenance Lab

**A local research workbench for media provenance.** Inspect embedded Content
Credentials and metadata, create controlled test copies, and keep measurements
and detector evidence attached to the exact files you tested.

Provenance Lab is a Windows application with a browser interface. It preserves
uploaded originals, runs built-in analysis locally, and exports reproducible
experiment records. No detector account is needed for inspection, metadata-copy
experiments, compression tests, or local processing comparisons.

**It does not include a SynthID image/video decoder, a verified universal
watermark remover, or a TikTok detection predictor.** Metadata, C2PA credentials,
invisible watermarks, and platform labels are different signals. The app records
what was measured and leaves untested signals as **Not tested**.

## Get started on Windows

1. [Download the source ZIP](https://github.com/saqib-bashir/provenance-lab/archive/refs/heads/main.zip) and extract it into a writable folder, or clone [this repository](https://github.com/saqib-bashir/provenance-lab).
   Run the application from the extracted folder, not from inside the ZIP.
2. Install 64-bit Python **3.11 or newer**, with `python` available on `PATH`.
   Python 3.13 is the documented reference environment.
3. For video work, install **FFmpeg and ffprobe**, and add their executable
   directory to `PATH`. The processing presets require a build with `libx264`,
   `libvpx-vp9`, `libopus`, and AAC encoding support.
4. Double-click **`setup.bat`**. It creates `.venv` and installs the pinned Python
   dependencies from `requirements-lock.txt`. This step needs internet access.
5. Double-click **`start.bat`**. Keep its terminal window open while using the app.
   Press **Ctrl+C** in that window to stop the server.

The browser normally opens at `http://127.0.0.1:8761`. The launcher chooses another
free loopback port when necessary and prints the actual address. Starting it again
reopens the existing workspace instead of creating a second writer.

Check the prerequisites in a new PowerShell window:

```powershell
python --version
ffmpeg -version
ffprobe -version
```

Image operations can run without FFmpeg. Video operations require both FFmpeg
and ffprobe. See [Support](SUPPORT.md) if setup or launch fails, and
[Validation](VALIDATION.md) for the environments and checks actually recorded.

## Run your first experiment

1. Upload an image or video you own or have permission to test. An optional source
   model name is your declaration, not automatic model identification.
2. Choose **Inspect only** to capture baseline metadata, embedded C2PA results,
   media properties, and the file's SHA-256.
3. Choose an experiment appropriate to your question:

   | Experiment | What it does |
   |---|---|
   | **Verified video cleanup** | Rebuilds the video container and compares all retained encoded streams, decoded frames, audio blocks and timing. |
   | **Metadata removal copy** | Creates a separate copy with recognized metadata structures removed or neutralized, then rescans and checks preservation. |
   | **Rebuild as PNG** | Copies supported still images into a new PNG and checks displayed RGBA samples, including transparency. |
   | **Re-encode robustness test** | Produces a JPEG image or H.264/AAC video at a selected compression strength. |
   | **Create comparison set** | Creates one metadata copy and three compression variants, each starting from the same original. |
   | **Social-platform processing (local)** | Runs a client encode followed by a delivery encode, optionally after metadata removal. Video only. |
   | **Create processing comparison** | Creates metadata-only, processing-only, and removal-then-processing branches from the same original. |

4. Review before/after inventories, preservation checks, quality measurements,
   and scoped provenance assessments. A failed required preservation check fails
   the job rather than presenting its output as successful.
5. If you have compatible detector evidence, import its JSON, run a configured
   local detector, or record a manual observation. Results remain attributed to
   their source and bound to an original/output hash.
6. Download the report, study JSON, observation CSV, or reproducibility bundle.
   **Media is downloaded separately**; the bundle contains evidence and guides,
   not original media or generated copies.

Local processing presets are research approximations, **not Instagram or Meta's
exact processing recipe**. They do not predict whether TikTok will label a file.
The **Local processing stages** panel provides inspected intermediate files,
codec/frame-rate information, and recorded transformation commands. Read
[Platform processing](PLATFORM_PROCESSING.md) before interpreting these results.

## Verified video cleanup

Choose a video, select **Verified video cleanup**, then click **Run experiment**.
After verification, select **Download verified video**. Save the JSON report or
reproducibility bundle with the original and output. The app accepts MP4, MOV,
M4V, MKV and WebM with supported codecs from any source. Type the model and
version if known. No model account is required. Use a current FFmpeg build
with framehash, streamhash and demuxer time base support (tested with 7.1).

This mode copies playable video and audio into a fresh container, omits input
metadata mappings, chapters, subtitles, cover art and non-A/V tracks, and checks
the result before publishing it. It never falls back to lossy encoding.
It may reject files with changed timing, display settings, incompatible codecs
or incomplete verification. The source is preserved.

This is a metadata experiment. Encoded payloads stay intact, including any
watermark or identifying data inside them. New muxer tags, required technical
fields and unrecognized provenance may remain. Check C2PA status independently.
See [verification method](docs/VERIFIED_VIDEO.md) for exactly what is compared.

## GPT Image and video research

Use a JPEG, PNG or static WebP export. Choose the declared GPT Image 2.5 or 2.6
Sunburst or Flare identifier, or type the exact model or snapshot. **Inspect only**
reports recognized source types from image XMP, exposed video tags and active
C2PA actions. The display distinguishes generation from editing. Read validation
separately. A missing declaration does not establish how the file was created.

**Rebuild as PNG** preserves displayed 8-bit RGBA samples and an available RGB
ICC profile, while omitting other metadata. It can increase file size, change
color management or keep pixel watermarks. High precision and CMYK inputs and
grayscale ICC conversions are outside its scope. MP4 metadata copies now also
neutralize the top-level Adobe XMP UUID while preserving media offsets.

Under **Observation log**, use **Record a platform label check** for TikTok,
Instagram, Facebook or Threads. Check post and menu separately. Save each time
point with its own file hash and pseudonymous context. The study and CSV retain
the observations separately from detector results. The [field protocol](docs/THESIS_NOTES.md)
and [sources](docs/REFERENCES.md) explain how to interpret them.

## Supported inputs and operations

| Input | Local inspection | Metadata-copy method | Compression test | Two-stage video presets |
|---|---|---|---|---|
| JPEG (`.jpg`, `.jpeg`) | Image/EXIF fields; C2PA inspection attempt | Structural metadata editing | JPEG | — |
| PNG (`.png`) | Image fields; C2PA inspection attempt | Chunk-based metadata editing | JPEG | — |
| Static WebP (`.webp`) | Image fields; C2PA inspection attempt | Chunk-based metadata editing | JPEG | — |
| MP4, MOV, M4V | Container/stream/chapter tags; C2PA inspection attempt | Recognized boxes neutralized without moving media payloads | H.264/AAC | H.264 720p, H.264 1080p, VP9/Opus 720p |
| MKV, WebM | Container/stream/chapter tags; C2PA inspection attempt | Video/audio stream-copy remux | H.264/AAC | H.264 720p, H.264 1080p, VP9/Opus 720p |

Container support does not guarantee support for every codec, image mode, or
credential format. The C2PA SDK reports **present**, **not found**, **unavailable**,
or **error** separately; unsupported formats are not negative findings. Animated
images and other file extensions are not supported.

Metadata copying has a format-specific scope. Color profiles, codec data,
unknown private structures, and generated muxer tags can remain. EXIF-oriented
images may become orientation-normalized PNGs. MKV/WebM metadata copies omit
subtitles, attachments, other data streams, and chapters. Consult the recorded
method and residual inventory rather than assuming all provenance is gone.

## Read the evidence correctly

- **C2PA presence is not an AI-origin verdict.** Inspect the SDK's validation
  details separately. Remote manifests, external sidecars, recovery services,
  and live revocation checks are not queried.
- **Preservation checks have a scope.** Equal decoded image samples or encoded
  video/audio packet hashes do not establish identical rendering in every
  player or a color-managed visual match.
- **Quality is not watermark detection.** Images receive pixel-error metrics;
  eligible videos receive up to 12 aligned frame samples with PSNR/SSIM. Audio
  quality and unsampled frames are not measured. Changed dimensions or cadence
  can correctly produce **Not comparable**.
- **A missing label is not a successful removal trial.** Paired observations
  require matching detector, version, scope, threshold, evidence source, and
  source media. Missing or negative baselines, conflicting results, and identical
  assets remain explicit. Variants of one original are not independent samples.

HDR transcoding is rejected; metadata copying can retain HDR. Local platform
presets use the first playable video and first audio stream, normalize to square
pixels and 30 fps, and fit their bounds without cropping or upscaling. They reject
unsupported interlacing/display transforms. Compression can change transparency,
color, timing, and audio. Visible marks are not specifically removed.

## Privacy, storage, and limits

Built-in media processing runs on your machine. The interface loads no remote
frontend assets, and C2PA remote-manifest/OCSP fetching is disabled. Setup downloads
dependencies. A detector executable that you configure runs with your account's
permissions and can have its own network behavior; it is **not sandboxed** by
this application.

Jobs are stored in `workspace/jobs` until you delete them in the interface.
Deleting a job removes that job's stored files. There is no automatic retention
policy or application-level encryption. Reports and bundles can contain names,
metadata, local paths, and detector responses; review them before sharing.

| Limit | Default |
|---|---|
| Upload size | 1 GiB per file |
| Video duration | 30 minutes |
| Image / video-frame size | 40 / 36 megapixels |
| Media workers / active jobs / stored jobs | 2 / 4 / 50 |
| Free storage admission check | At least 4 GiB after active-job reservations; processing estimates can require more |
| Detector execution | One at a time; configurable timeout up to 300 seconds |

Storage estimates are admission checks, not an operating-system quota. Comparison
jobs can share immutable originals through hard links. Do not manually edit files
inside the job directory. Back up the workspace while the server is stopped if
you need to retain experiments through an upgrade.

This is a **single-user loopback application**, not an authenticated hosted
service. Do not expose its port to a network. See [Security](SECURITY.md) for the
trust boundaries and vulnerability-reporting guidance.

For an explicit port or a launch without opening a browser:

```powershell
.\.venv\Scripts\python.exe app.py --port 8762 --no-browser
```

`LAB_DATA_DIR` changes the **jobs directory**. `LAB_FFMPEG` and `LAB_FFPROBE` can
specify executable paths. Detector configuration belongs in `detector.json` in
the jobs directory's parent. See [Detector setup](DETECTOR_SETUP.md) for the
contract; no detector or model weights are bundled.

## Documentation

| Guide | Use it for |
|---|---|
| [Research guide](RESEARCH_GUIDE.md) | Study design, the Seedance/TikTok question, evidence interpretation, and primary sources |
| [Platform processing](PLATFORM_PROCESSING.md) | Exact local presets, stage controls, and interpretation limits |
| [Detector setup](DETECTOR_SETUP.md) | Hash-bound evidence imports and the local executable contract |
| [Detector access](DETECTOR_ACCESS.md) | Provider access requirements and watermark decoding versus classification |
| [Validation](VALIDATION.md) | Recorded automated tests, smoke tests, and browser acceptance |
| [Original audit](AUDIT.md) | Findings that motivated the replacement implementation |
| [Architecture](docs/ARCHITECTURE.md) | Components, data flow, job state, and trust boundaries |
| [Contributing](CONTRIBUTING.md) | Development setup, checks, and pull-request expectations |
| [Support](SUPPORT.md) · [Security](SECURITY.md) | Troubleshooting and responsible issue reporting |
| [Changelog](CHANGELOG.md) | Release history |

To run the test suite, follow [Contributing](CONTRIBUTING.md). Historical test
counts in the validation record describe that recorded build; they are not a
claim that every platform or private detector has been validated.

## License

[Apache License 2.0](LICENSE). See [project and dependency notices](NOTICE.md).
