# Changelog

This project follows [Semantic Versioning](https://semver.org/).

## [0.3.0] - 2026-12-31

- New: FragClip tells you when a new version is out and can install it for you (portable `FragClip.exe` only).
- New: **Settings → Updates**, with **Check for updates** and a switch for the automatic check.
- Safe by design: the download is verified, `data\` and `config\` are never touched, and the old version comes back if the new one does not start.
- New: `RESTORE FRAGCLIP.cmd` appears during an update and brings the old version back after a power cut.
- v0.2.0 has no updater, so it must be updated by hand once.

## [0.2.0] - 2026-12-31

- First public download. See the [release notes](docs/releases/v0.2.0.md).
