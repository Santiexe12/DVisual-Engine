# D’Visual Studio
**Local modular game-development asset creation and preparation toolkit.**

Alpha 0.22.3 · Windows x64 · [Español](README.md)

D’Visual brings character creation, animation, resource management and game-oriented planning into a shared desktop workspace. The reference Windows distribution uses a graphical installer and a private Python runtime, avoiding a requirement for system-wide Python or a terminal during normal use.

> **Alpha.** This repository documentation prepares a future open-source publication. A suite-wide license and public redistribution have not yet been approved. Existing module and third-party licenses remain in effect.

| Studio | Purpose |
|---|---|
| Character Studio | 3D humans, clothing, materials and export with the Blender/MPFB2 workflow. |
| Motion Studio | Body and hand motion capture. |
| Animation Studio | Animation transfer, review and editing. |
| Facial Studio | Facial capture, expressions and visemes. |
| Optimization Studio | Geometry, texture and LOD analysis/optimization and export. |
| Asset Studio | Game asset library and organization. |
| Folder Optimizer | Folder analysis, organization plans and recovery. |
| NPC Drawer | Spatial planning, navigation nodes, routes, zones and schedules. |
| Voice Studio | CPU-based local voice synthesis and dialogue projects. |

A shared visual engine and workspace provide project management, themes, search, onboarding and recovery. The reference build also includes EDIE/D’evil auxiliary tools; their public scope is under review.

## Local installation
Once an approved Windows x64 pre-release exists, download its distribution archive from Releases, verify the published SHA-256, extract it and keep DVisualStudio_Setup.exe beside DVisualStudio_payload.zip. Run the graphical setup, then open the installed DVisual Studio shortcut. External engines and optional AI models are prepared separately in the relevant studios. The source archive is not the installer.

## Requirements and limitations
The reference runtime is CPython 3.11.18, PySide6/Qt 6.8.3 with a Tk classic recovery mode, targeting Windows x64. Exact supported Windows editions, storage needs and physical device coverage remain to be measured. The lightweight UI profile targets machines with 4 GB RAM, but full studio/model performance is not guaranteed on those machines. Hardware capture and export to external engines require appropriate equipment/software. Keep project backups; this is not a stable production release.

## Project
[Architecture and layout](docs/REPOSITORY_LAYOUT.md) · [Development](docs/DEVELOPMENT.md) · [Release process](docs/RELEASE_PROCESS.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Support](SUPPORT.md).

## Licensing
Character and Optimization declare GPL-3.0-or-later. Suite-wide licensing is pending owner authorization; component licenses, third-party notices, asset/model rights and release obligations remain separate. See [license decision](docs/LICENSE_DECISION.md), [notices](THIRD_PARTY_NOTICES.md), [asset credits](ASSET_ATTRIBUTIONS.md), and [SBOM](docs/compliance/README.md).
