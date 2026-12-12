# Contributing

Changes should make local media experiments safer to run, easier to reproduce,
or more accurately reported. Preserve the distinction between metadata inspection,
credential validation, media quality, and detector evidence.

## Development setup

Use a separate checkout and synthetic media. Follow the Windows prerequisites in
[README.md](README.md), then run these commands from the repository root:

```powershell
.\setup.bat
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Video tests need FFmpeg and ffprobe on `PATH`, or valid `LAB_FFMPEG` and
`LAB_FFPROBE` paths. The full processing suite needs H.264, VP9, AAC, and Opus
encoders. Read skipped tests as missing coverage, not as passes.
`requirements-lock.txt` records the reference environment; do not regenerate it
from an unrelated global installation.

For a development server with separate job storage:

```powershell
$env:LAB_DATA_DIR = Join-Path $PWD 'workspace\dev-jobs'
.\.venv\Scripts\python.exe app.py --no-browser
```

Open the loopback address printed in the terminal. Tests normally create temporary
directories below `workspace/test-runs`; `LAB_TEST_ROOT` can relocate them. Do not
point tests at retained research jobs.

## Reviewable changes

- Explain the concrete problem, expected behavior, and reproduction. Discuss a
  new detector integration, format, or processing mode before a large change.
- Keep originals unchanged, record exact transformation parameters, and make
  failures distinct from absent credentials or negative detections.
- Add regression coverage for a bug or new contract. Generate test media and
  ephemeral signing credentials instead of committing user uploads, private
  detector responses, accounts, keys, or model weights.
- Run affected tests during development and the full suite before proposing a
  merge. Report the commands, results, skipped checks, and missing dependencies.
  Do not replace historical validation results with an unrun claim.
- For UI changes, check upload errors, pending/completed/failed jobs, history
  navigation, narrow screens, and downloads. Keep external text in safe DOM nodes
  and preserve the script-nonce mechanism.
- Update the relevant guide when behavior, limits, formats, evidence schemas, or
  interpretation changes. See [Architecture](docs/ARCHITECTURE.md) for components
  and [Research guide](RESEARCH_GUIDE.md) for experimental constraints.

Pull requests should state what changed, why, and how it was checked. Include
sanitized screenshots for visual changes and a small synthetic reproduction for
media failures. Exclude `.venv`, workspaces, detector configuration, generated
output, and caches from the diff.

## Research and security

Do not infer universal watermark removal from a parser result, compression score,
or missing platform label. Retain detector identity, version, scope, evidence
origin, threshold, and the tested file hash. Unsupported checks remain explicitly
untested or inconclusive.

Use [Security](SECURITY.md) for suspected vulnerabilities, not a public issue
containing an exploit, sensitive media, or credentials. Ordinary bugs and feature
requests follow [Support](SUPPORT.md). This guide does not grant additional rights
to use or redistribute the repository.

For versioning, source archive verification and publication steps, see
[Releasing](docs/RELEASING.md).
