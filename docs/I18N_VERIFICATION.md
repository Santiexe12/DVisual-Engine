# Alpha 0.24 — verification record / informe de verificación

Date: 2026-12-25. Source baseline: DVisual-Studio-Repositorio-Alpha-0.23.zip provided by the project owner. No provider downloads, global environment changes, actual game data, model processing or external hardware used.

| Check | Result |
|---|---|
| Python source parsing | PASS — 478 Python source files parsed |
| Locale preference, subprocess inheritance, invalid/corrupt preference and atomic failure | PASS |
| Catalogued Workspace descriptions, nine studio guides plus Home, 20 EDIE tool descriptions, bilingual search and preservation of project state | PASS |
| Exact label and structured diagnostic translation, preserved paths and SHA-256 | PASS |
| Bounded translation cache and memory measurement | PASS — 274,576 byte catalogue; 1,927,375 byte peak Python allocation in tracemalloc for catalogue loading plus 1,800 lookups (not whole application RSS) |
| Locale catalogue inventory | 1,687 ES→EN entries; 1,658 EN→ES entries; 85 EN / 56 ES structured templates |
| Qt settings UI and readonly combo identity | PASS — actual PySide2/Qt5 offscreen on Linux; toggle EN→ES, persist and rebuild Workspace |
| Existing first-run guides: Home, Character, Motion, Animation, Facial, Optimization, Asset, Folder Optimizer, NPC Drawer, Voice | PASS — 10 distinct UI runs in English; next/back, completion, persisted marker, reopen and skip |
| Qt native controls | PASS — button, spinbox and canvas event dispatch |
| EDIE integration | PASS — 91 synthetic resources, audio, dialogue, filters, pagination, export, close/reopen, original files unchanged. This is not execution of every action in all 20 tools. |
| Existing diagnostic checks | PASS — 3 tests: integrity, cancellation/timeout, repair consent |
| Existing workspace checks | PASS — 3 tests: workspace state, dispatch, Windows entry paths; 1 visual Tk test skipped because no display |
| Linux shell and C | PASS — sh syntax, gcc C11 syntax with warnings as errors |
| Linux public bootstrap package creation | PASS — dpkg-deb 0.24~alpha2, 941 app files; generated manifest verified in staging and catalogue compared byte-for-byte. Build only, no dependency downloads or native installation. |
| Windows setup source | Static checks PASS: worker boundary, SHA-256 pin, localized display calls, embedded wrapper command length. Native PowerShell parser and WinForms installation NOT RUN (no PowerShell/Windows host). |
| License and dependency locks | All source baseline license, notice, attribution, and lock files retained byte-for-byte. No original paths deleted. No new runtime, dependency, private project or executable added to repository. |
| Repository ZIP | Source-only cumulative archive; verified against original baseline and SHA-256 inventory. |

## Remaining release gates

- Native Windows 10/11 x64 setup and repair, target locked Python 3.11/PySide6, Windows file-dialog language and launch/exit.
- Native Linux Mint/Ubuntu preparation, Cinnamon/GNOME, Tk classic visual execution and target runtime, hardware/camera/audio/GPU. No 4 GB hardware benchmark was run.
- Localization review of all action-specific conditions inside the 20 EDIE tools and nine studios; unrecognized external error text, legacy composed messages and some data-bound table values remain in their original language. The application provides Spanish and English at the main presentation layer; exhaustive localization of runtime-dependent paths is not certified.
- No changes to the open source authorization or historical verification results. This is a source release candidate, not a signed executable distribution or stable release. Publish with tag v0.24-alpha as a pre-release, without uploading the private runtime or test .deb.

The earlier Alpha 0.23 verification reports document historical results; consult this file for checks actually performed for 0.24.
