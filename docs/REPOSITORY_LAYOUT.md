# Estructura propuesta
Esta distribución conserva el layout de la aplicación, para evitar romper imports, rutas del instalador y manifiestos. La carpeta interna DVisualStudio_PORTABLE y desktop_sources provienen de la versión completa autorizada. El instalador está en release_artifacts/Windows/ (ignorado por Git).

```
DVisual-Studio/
├── README.md / README.en.md / CHANGELOG.md
├── CONTRIBUTING.md / SECURITY.md / SUPPORT.md
├── THIRD_PARTY_NOTICES.md / ASSET_ATTRIBUTIONS.md
├── LICENSES/                # textos preservados e índice; LICENSE raíz tras autorización
├── docs/                    # guía, metadatos, compliance, SBOM
├── .github/                 # templates de Issues y PR
├── .gitignore
├── DVisualStudio_PORTABLE/
│   ├── launcher.py / desktop_manager.py / bundled_runtime.py
│   ├── desktop/ / workspace/ / qtui/ / visual_core/
│   ├── character_core/ / multicam_mocap_core/
│   ├── optimization_core/ / asset_core/ / folder_optimizer/
│   ├── npc_drawer/ / voice_core/
│   └── edie/                # alcance aprobado; no publicar scripts del juego sin permiso
└── desktop_sources/          # fuente instalador y recursos de build autorizados
```

Fuente real: extraer versión original a directorio distinto; trasladar solo los archivos autorizados conservando nombres, pruebas sintéticas, licencias, datos pequeños imprescindibles y catálogos. Los archivos legítimos de test (.obj, .glb, fixtures .zip) no se ignoran por tipo en bloque. Comprueba dependencias entre EDIE, Workspace y Optimization antes de excluir cualquier componente. Si una exclusión rompe la aplicación, bloquea el lanzamiento y prepara una distribución aprobada con cambios revisados; no borres módulos silenciosamente.

Fuera de Git: runtime instalado, wheels, binarios generados, modelos/cachés, payload y ZIP acumulativo, logs, proyectos privados, auditoría privada. Los avisos de runtime y BUNDLE se pueden conservar como texto tras revisión; no el runtime de 27.727 archivos. La lista de archivos a publicar debe revisarse manualmente y compararse con inventario; .gitignore no es control de acceso y no retira archivos ya indexados. No crear submódulos ni reestructurar los núcleos sin autorización.

La raíz de esta carpeta es el repositorio; no copiar release_artifacts a Git. SUITE_MANIFEST.json describe el payload instalado, no el checkout fuente con exclusiones.
