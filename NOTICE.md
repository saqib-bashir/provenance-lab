# Project and dependency notices

Provenance Lab is an independent research application. It is not affiliated with,
endorsed by, or an implementation of a private detector operated by Google,
ByteDance, TikTok, Meta, or the C2PA initiative. Product and organization names
identify the technologies discussed by the research documentation.

No proprietary image/video watermark model, provider credential, media dataset,
FFmpeg binary, or third-party Python package is distributed in the source release.
Setup installs the Python packages named in the requirements files. FFmpeg and
ffprobe are installed separately. Those dependencies retain their own licenses
and notices; the project's license does not replace those terms.

The test suite creates synthetic media and ephemeral test certificates. The
certificates are deliberately untrusted and do not represent a verified identity.
No real private signing keys or experimental media belong in this repository.

Provenance Lab is distributed under the [Apache License 2.0](LICENSE).
