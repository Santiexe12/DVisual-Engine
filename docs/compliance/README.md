# Inventario y cumplimiento
Esta carpeta representa **Alpha 0.22.3 RC original**, no el futuro release modificado.
- DEPENDENCIES.csv: 75 distribuciones de primer nivel y 12 anidadas; versión, declaración original y normalización conservadora, conclusión NOASSERTION, evidencia, origen, hashes de wheel y revisión pendiente.
- MODULES_AND_NATIVE.csv: código, bibliotecas nativas y componentes externos, límites de licencia.
- CHARACTER_ASSETS.csv / VOICE_MODELS.csv: créditos por recurso registrado y archivos del catálogo opcional; no son garantía de permisos.
- BUNDLE_0.22.3.json: catálogo original 73 wheels, base y FFmpeg con hashes.
- SBOM.spdx.json: SPDX 2.3, inventario a nivel paquete. CONTAINS denota presencia observada; no es grafo completo de dependencias. Los 12 anidados no son wheels extra. Componentes opcionales aparecen separados sin relación de contenido. Se conserva NOASSERTION en campos no decididos. Los hashes de wheel están como comentario, no como hashes del árbol instalado. La licencia CC0-1.0 del documento SPDX es del formato de datos del SBOM, no de DVisual.
- CORRESPONDING_SOURCE.md / SOURCES.md: plan de fuentes y fuentes primarias consultadas.

El SBOM no certifica exhaustividad de componentes internos de DLL, licencias, seguridad ni vulnerabilidades. Se generó a partir del kit textual y deberá regenerarse/validarse con el candidato completo; en particular Qt 6.8.3, OpenCV, SDL, PyTorch, runtime nativo y sus componentes incorporados.

## Alpha 0.23
El lock de Linux x86_64 está en desktop_sources/linux/runtime-lock.json y el inventario de archivos y avisos de paquetes se incluye en el .deb. Windows conserva el runtime de 0.22.3. El SBOM anterior sigue siendo histórico y no sustituye un SBOM de Linux ni una revisión de publicación.

## Inventarios de revisión Alpha 0.23
- RUNTIME_PACKAGES_023.csv: 174 metadatos observados entre ambas plataformas (incl. 24 anidados); RUNTIME_LICENSE_FILES_023.csv: rutas/huellas de avisos relacionados (no inventario universal de copyright).
- WINDOWS_RUNTIME_LOCK.json y FFMPEG_LINUX_BUILD.txt: referencias exactas al runtime base y build Linux; lock Linux en desktop_sources/linux.
- upstream-notices/PROVENANCE.json: URL y hashes de sdist y archivos de licencia recuperados; no afirmar fuente correspondiente completa de ruedas compiladas sin pruebas.
- ASSETS_VERIFIED_023.csv: hashes comprobados y evidencia de procedencia.
- El detalle privado de exclusiones no se publica; se describe su alcance en ASSET_ATTRIBUTIONS.md.
- El SBOM SPDX viejo sigue siendo histórico 0.22.3; los CSV nuevos no son un SBOM SPDX exhaustivo.

## Edición pública
Las dependencias no están incluidas en el código ni los instaladores online. Los locks de instalación online se encuentran en DVisualStudio_PORTABLE/desktop/online-linux.json y online-windows.json: URL exacta, versión, tamaño y SHA-256. Los inventarios previos describen la base privada; FFmpeg online usa la etiqueta fechada autobuild-2026-12-25-12-42. Los avisos siguen disponibles como referencia y los archivos originales del runtime local se conservan al instalar.
