# D’Visual Engine

[![D’Visual Engine — Open-source tools for game developers](docs/assets/github-banner.png)](https://github.com/Santiexe12/DVisual-Engine/releases/tag/v0.25-alpha)

**A modular local desktop toolkit for independent game developers.**

Alpha 0.25 · GPL-3.0-or-later · Windows x64 / Linux x64 · [Español](README.md)

## Downloads

| Platform | Download | Installation |
|---|---|---|
| Windows x64 (10/11) | [Installer ZIP](https://github.com/Santiexe12/DVisual-Engine/releases/download/v0.25-alpha/DVisual-Engine-Alpha-0.25-Windows-x64.zip) | Extract the entire ZIP and open `DVisualEngine_Setup.exe`. |
| Linux amd64 (Ubuntu 24.04 / Mint 22.x) | [DEB installer](https://github.com/Santiexe12/DVisual-Engine/releases/download/v0.25-alpha/DVisual-Engine-Alpha-0.25-Linux-amd64.deb) | Open with the graphical package manager. |
| Source code | [Source ZIP](https://github.com/Santiexe12/DVisual-Engine/releases/download/v0.25-alpha/DVisual-Engine-Alpha-0.25.zip) | See the [development guide](docs/DEVELOPMENT.md). |

[Alpha 0.25 release notes](https://github.com/Santiexe12/DVisual-Engine/releases/tag/v0.25-alpha) · [Roadmap](docs/ROADMAP.md#english) · [Report an issue](https://github.com/Santiexe12/DVisual-Engine/issues/new/choose)

> **Pre-release.** These are installer candidates awaiting native validation, not stable installers. Initial setup requires Internet; the Windows installer is not digitally signed. See the [verification report](docs/REBRAND_VERIFICATION_025.md).

## About

Formerly D’Visual Studio, now D’Visual Engine since Alpha 0.25. This is a toolkit, not a game runtime engine. [Upgrade and history](docs/REBRAND_025.md).

## Studios

| Studio | Purpose |
|---|---|
| Character Studio | Create 3D humans, clothing and materials through Blender/MPFB2. |
| Motion Studio | Body and hand motion capture. |
| Animation Studio | Transfer, review and edit animations. |
| Facial Studio | Facial expressions, capture and visemes. |
| Optimization Studio | Geometry, textures, LOD and export. |
| Asset Studio | Game asset library. |
| Folder Optimizer | Analyze and organize folders with recovery. |
| NPC Drawer | Spatial maps, waypoints, routes, zones and NPC schedules. |
| Voice Studio | Local CPU speech synthesis and dialogue with Pocket TTS. |

The Workspace offers search, favorites, themes, guides, projects and recovery. It includes auxiliary D’evil/EDIE utilities, without Zombodia game assets.

**Language:** Settings → Language / Idioma → Español or English. Close active studios and other windows first; the workspace refreshes and newly opened studios inherit the preference. Online installers also offer a language choice. Project data, paths, voice content and diagnostic identifiers remain unchanged. See [internationalization and verification](docs/I18N.md).

Public installers obtain pinned, hash-checked dependencies directly from their original providers, installing a private runtime. No system Python or manual terminal commands are required. Internet is required for initial preparation and optional models/external tools. Windows setup needs native validation before production use; Linux targets Ubuntu 24.04 / Mint 22.x with Ubuntu userspace/X11 virtual tests, not full desktop sessions. Read the release notes before installing. This is Alpha software, without warranty. Hardware capture, engine integrations and 4 GB RAM performance require additional real-device testing.

Project-owned source and original generated resources: [GPL-3.0-or-later](LICENSE), [scope](LICENSE_SCOPE.md). Third-party terms remain unchanged: [notices](THIRD_PARTY_NOTICES.md), [asset attributions](ASSET_ATTRIBUTIONS.md), [dependency inventories](docs/compliance/README.md).

[Development](docs/DEVELOPMENT.md) · [Release process](docs/RELEASE_PROCESS.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)
