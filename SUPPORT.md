# Support and troubleshooting

Start with the experiment's error and the terminal running the local server.
Failed inspection, missing dependencies, unavailable detectors, and completed
negative findings are deliberately different outcomes.

## Common problems

| Symptom | What to check |
|---|---|
| `python` is missing or opens the Store | Install 64-bit Python 3.11+ with `python` on `PATH`. Open a new terminal, check `python --version`, and rerun `setup.bat`. |
| Dependency installation fails | Keep the first pip error. Check network access and Python architecture/version. Do not disable certificate verification to force installation. |
| Packages are missing at launch | Run `setup.bat` in the extracted repository folder. `start.bat` uses that folder's `.venv`. |
| FFmpeg or ffprobe is unavailable | Check both commands in a new terminal. Add their executable folder to `PATH`, or set `LAB_FFMPEG` and `LAB_FFPROBE` before launch. |
| An encoder is unavailable | The FFmpeg build must include the encoder named in the error. Processing presets use `libx264`, `libvpx-vp9`, AAC, and `libopus`. |
| The browser cannot connect | Keep the server terminal open and use its printed loopback address. The port may differ from 8761. If using `--port`, choose a free port or omit the option. |
| Missing session token | Reload the page after a restart. The token belongs to one server launch. |
| Capacity or free-space admission fails | Wait for active work, remove unwanted experiments through the UI, or free disk space. Comparison sets need multiple free job slots and can reserve substantial storage. |
| C2PA is `unavailable` or `error` | Read the credential details. Unsupported formats, dependency problems, and malformed credentials are not `not_found`. |
| Quality is `not_comparable` | Read its scope/reason. Resizing, frame-rate changes, missing frame counts, or unmatched timestamps can prevent a valid comparison. |
| Local detector button is disabled | No compatible detector is configured, or its media types exclude this asset. See [Detector setup](DETECTOR_SETUP.md). No account or model is supplied. |
| Evidence hash is rejected | Select the exact original/output tested. Editing or re-encoding changes its SHA-256. Do not substitute a different hash to import an unrelated result. |
| A job was interrupted | It becomes failed on restart, not resumed. Upload again, or delete a failed comparison child and recreate its set to retry the missing variant. |
| A browser preview is blank | Some codecs/containers cannot play in that browser. Download the asset and inspect the report; preview failure alone does not establish corruption. |

[README.md](README.md) lists supported extensions and limits. HDR transcoding,
animated images, and unsupported display transforms are explicit limits. Valid
but unsupported media can fail a processing job.

## Submit a useful report

Use this repository's **Issues** tab for ordinary bugs and feature requests.
Include the application release/commit, Windows/Python/tool versions, operation,
preset/strength, and relevant input extension, dimensions, duration, and codec.
Give exact steps, the expected result, the actual result, and the full relevant
error. State whether a small synthetic file reproduces it.

Reports and evidence ZIPs can expose metadata, names, paths, and detector
responses. Share sanitized excerpts or synthetic reproductions. Do not attach
your whole workspace, detector credentials/configuration, or private media to a
public issue. Follow [Security](SECURITY.md) for vulnerabilities.

## Upgrade or move a workspace

Stop the server before replacing application files or backing up retained jobs.
Keep a separate backup of `workspace`, or your custom `LAB_DATA_DIR` and its
adjacent detector configuration. Install the new version's dependencies and
restart. Check [CHANGELOG.md](CHANGELOG.md) for release-specific changes; no
general downgrade or cross-version migration guarantee is made.

`LAB_DATA_DIR` is the jobs directory itself. Place `detector.json` in its parent.
Do not manually move or edit individual job files while the server is running.
An experiment evidence ZIP supports review but is not a full media/workspace
backup.
