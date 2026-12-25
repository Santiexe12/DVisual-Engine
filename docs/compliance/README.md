# Inventario y cumplimiento
Esta carpeta representa **Alpha 0.22.3 RC original**, no el futuro release modificado.
- DEPENDENCIES.csv: 75 distribuciones de primer nivel y 12 anidadas; versión, declaración original y normalización conservadora, conclusión NOASSERTION, evidencia, origen, hashes de wheel y revisión pendiente.
- MODULES_AND_NATIVE.csv: código, bibliotecas nativas y componentes externos, límites de licencia.
- CHARACTER_ASSETS.csv / VOICE_MODELS.csv: créditos por recurso registrado y archivos del catálogo opcional; no son garantía de permisos.
- BUNDLE_0.22.3.json: catálogo original 73 wheels, base y FFmpeg con hashes.
- SBOM.spdx.json: SPDX 2.3, inventario a nivel paquete. CONTAINS denota presencia observada; no es grafo completo de dependencias. Los 12 anidados no son wheels extra. Componentes opcionales aparecen separados sin relación de contenido. Se conserva NOASSERTION en campos no decididos. Los hashes de wheel están como comentario, no como hashes del árbol instalado. La licencia CC0-1.0 del documento SPDX es del formato de datos del SBOM, no de DVisual.
- CORRESPONDING_SOURCE.md / SOURCES.md: plan de fuentes y fuentes primarias consultadas.

El SBOM no certifica exhaustividad de componentes internos de DLL, licencias, seguridad ni vulnerabilidades. Se generó a partir del kit textual y deberá regenerarse/validarse con el candidato completo; en particular Qt 6.8.3, OpenCV, SDL, PyTorch, runtime nativo y sus componentes incorporados.
