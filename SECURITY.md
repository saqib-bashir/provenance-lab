# Security

Provenance Lab is designed for one user running a local Windows application.
It is not a hardened service for untrusted tenants or a sandbox for hostile media
and executable code.

## Operating boundaries

- The launcher binds to loopback. Host/origin checks, mutation tokens, path
  containment, and browser headers reduce local web attack exposure; they do not
  provide account authentication. Do not expose the port through a proxy, tunnel,
  shared host, or external network interface.
- Pillow, the C2PA SDK, FFmpeg, and ffprobe parse media under the user's operating
  system account. Size/time limits do not eliminate parser vulnerabilities. Use
  reviewed dependency/tool updates and an isolated environment for intentionally
  hostile samples.
- A configured detector is a **trusted executable**, not sandboxed code. The app
  passes a copied input, checks hashes, and bounds runtime/output, but does not
  restrict filesystem, network, or child-process access. Configure only software
  you trust and are authorized to run.
- Workspaces and exports are not encrypted by the app. They may contain original
  media, identifying metadata, local paths, credential records, and detector
  evidence. Use operating-system access controls and review exports before
  sharing. Deleting a job is not secure erasure of storage or backups.
- Comparison jobs can hard-link uploaded originals. Treat workspace files as
  application-managed, immutable evidence; edit external copies instead.

Built-in processing does not call cloud detection services. Offline C2PA
inspection disables remote-manifest and OCSP fetching. Dependency installation
and an operator-configured detector have separate network behavior.

## Report a vulnerability

Use **Security → Report a vulnerability** on this repository if private reporting
is available. If it is absent, request a private reporting channel through the
repository's existing collaboration channel without posting exploit details,
private files, or secrets. For a public repository, any initial issue should only
request private contact. No separate maintainer address or response-time
commitment is defined here.

Include the affected release/commit, Windows/Python/media-tool versions, impact,
and a minimal synthetic reproduction. Useful impact descriptions include reading
outside the workspace, overwriting originals, executing unintended commands, or
exposing media to a remote origin. State expected and observed behavior and any
workaround tested.

Do not test against another person's files, public instances, or unrelated
services. Redact credentials and identifying metadata. Unsupported-format errors
and detector-access requests belong in [Support](SUPPORT.md), unless they reveal
a security impact.
