# Preparing a release

Work from the repository root. Keep the app stopped while updating an installed
copy, and back up the local workspace separately. Experimental media and reports
are not part of a source release.

1. Set the literal `VERSION` in `app.py`, the version and release date in
   `CITATION.cff`, and the matching entry in `CHANGELOG.md`.
2. Install the pinned environment and development dependencies. Run:

   ```powershell
   .venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
   .venv\Scripts\python.exe scripts\build_release.py --self-test
   ```

3. Record the actual test results and any browser/media acceptance checks in
   `VALIDATION.md`. Distinguish local validation from CI results; do not claim
   remote checks passed before the GitHub Actions run completes.
4. Build and independently verify the source archive:

   ```powershell
   .venv\Scripts\python.exe scripts\build_release.py --output-dir dist
   .venv\Scripts\python.exe scripts\build_release.py --verify dist\provenance-lab-2.2.1.zip
   ```

   Substitute the selected version in the verification command. The builder
   creates a ZIP, an external `.manifest.json`, and a `.sha256` file. It also
   embeds the manifest in the archive. Identical source bytes and version yield
   identical release bytes; timestamps do not change the package.
5. Review the manifest's file list before publishing. The allowlist excludes
   workspaces, environments, media, local detector configuration, credentials,
   and Git history. It cannot recognize a secret pasted into an allowed source
   file; review the actual staged diff as well.
6. Commit the reviewed source and publish the commit to the intended repository.
   Once CI succeeds, tag that commit with its version and attach the ZIP,
   manifest and checksum file to the corresponding GitHub release. Keep repository
   visibility and licensing consistent with the owner's choices.

The archive is a source distribution, not a standalone executable or bundled
Python installation. Recipients follow the fresh-install steps in the README.
Dependency licenses and FFmpeg build terms remain separate from the project's
license; see `NOTICE.md`.
