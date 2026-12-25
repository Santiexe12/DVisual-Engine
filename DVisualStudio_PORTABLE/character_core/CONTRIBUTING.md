# Contribuir

## Preparar el entorno
    python3.11 -m venv .venv && . .venv/bin/activate
    pip install -e ".[test]"
    character-core setup && character-core doctor
    pytest

Sin motor, las pruebas reales se omiten con su motivo (`SKIPPED`). Variables opcionales para cubrirlo todo:
`CHARACTER_CORE_BPY_PYTHON` o `CHARACTER_CORE_BLENDER`, `CHARACTER_CORE_SYSTEM_PACK` (ZIP oficial de recursos) y
`CHARACTER_CORE_GLTF_VALIDATOR`.

## Criterios
- Probar comportamiento con el motor real; un doble no demuestra generación ni exportación.
- Un fallo corregido lleva una prueba que lo reproduce.
- Recursos nuevos: solo CC0 o CC BY con autor y fuente en `assets_manifest.json`. Nada NC, ND o sin licencia clara.
- El código es GPL-3.0-or-later.

## Informar un defecto
Indique pasos, resultado esperado y obtenido. `character-core diagnostics diag.zip <proyecto>` reúne entorno y
registros con las rutas ocultas; revíselo antes de compartirlo. No envíe modelos, fotos ni datos privados.
