# Avisos de terceros — Alpha 0.23, base histórica Windows
Este inventario histórico refleja el software observado en el inventario de la distribución Windows y los componentes opcionales declarados. No es prueba de cumplimiento ni concesión de licencia. Consulta las copias exactas en [LICENSES](LICENSES/README.md) y el [índice por nombre y hash](LICENSES/INDEX.csv). Preserva copyright y avisos originales junto a cada componente; añadir los que falten, especialmente los nativos.

## Componentes descargados por la instalación en línea (inventario histórico)
| Componente | Versión / declaración | Evidencia y consideración |
|---|---|---|
| CPython | 3.11.18, build Astral 20261215 | runtime/LICENSE.txt; BUNDLE con hash de origen. PSF y avisos de componentes incluidos. |
| PySide6 Essentials, Shiboken6, Qt | 6.8.3; metadata LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | Condiciones aplicables por módulo; no asumir licencia comercial. Identificar Qt y terceros reales de cada DLL/plugin. |
| Tcl/Tk | 8.6 (informe 0.22.2 Tk 8.6.15) | Licencias específicas, versiones de cada librería y avisos de componentes por verificar. |
| FFmpeg/FFprobe/FFplay | 8.1 shared LGPL según BUNDLE | runtime/media/LICENSE.txt; build BtbN. Código exacto/configuración, dependencias, DLL separadas. |
| OpenCV | opencv-contrib-python 4.14.0.94; metadata Apache 2.0 | cv2/LICENSE.txt y LICENSE-3RD-PARTY.txt; auditar wrapper, componentes y DLL FFmpeg incluida por separado. |
| MediaPipe | 0.10.32; Apache 2.0 declarada | Verificar modelos/datos contenidos en wheel y licencias separadas de descargas. |
| NumPy | 2.4.6; declaración múltiple BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Licencias y dependencias nativas, no limitar a BSD. |
| PyTorch | 2.9.1+cpu; BSD-3-Clause declarada | Preservar avisos de terceros (incluidas DLL); revisar fuente del build CPU. |
| Pocket TTS | 4.0.1; MIT acreditada en texto local del wheel y de Voice; METADATA sin licencia | Kyutai, commit a922b912dfa366975294afb568d815b305acde5d según aviso local; modelos/pesos no empaquetados. |
| pygame-ce | 2.5.3; metadata LGPL v2.1 | SDL2 y librerías imagen/audio/fuentes; texto exacto de pygame no presente en inventario de avisos vinculado; recuperar. |
| Pillow, SciPy, matplotlib y otras | Según DEPENDENCIES.csv | Revisar extensiones y recursos (incluidas fuentes), licencias mixtas, textos exactos. |
| MS runtimes | DLL presentes dentro CPython/Qt y otras ruedas | No atribuir licencia open source; verificar REDIST y derechos de cada ruta/revisión. |

Los 75 paquetes de primer nivel (73 wheels fijados + pip y setuptools de base) y los 12 metadatos anidados se enumeran individualmente, con origen, versión, declaración original/SPDX conservador, evidencia, hashes de wheel y acción pendiente en [DEPENDENCIES.csv](docs/compliance/DEPENDENCIES.csv). La licencia declarada no es una conclusión jurídica. Los hashes de wheels no son hashes del árbol instalado. [Módulos y binarios](docs/compliance/MODULES_AND_NATIVE.csv) distingue otros componentes. La matriz incluye los paquetes cuyos avisos no se localizaron: flatbuffers 25.12.19, pygame-ce 2.5.3, sentencepiece 0.2.3, tokenizers 0.23.2. Textos de versiones exactas recuperados en docs/compliance/upstream-notices.

## Software externo, no distribuido como binario por esta referencia
- MakeHuman Community / MPFB2 2.0.18, commit d0a32e57a7f915cb2f2b95410e2117648c7bbb7e, GPL-3.0-or-later para código según lock y aviso, CC0-1.0 para recursos del proyecto. Blender se prepara externamente; licencia GPL según aviso. No se atribuye a toda exportación una licencia del programa.
- Godot, MIT según documentación local, herramienta externa; glTF-Validator Apache-2.0 solo pruebas. No declarar sus binarios incluidos.
- Kyutai Pocket TTS sin clonación: modelos, tokenizers y estados de voz opcionales descargables, no presentes como pesos en el ZIP según kit. No confundir software MIT y modelos CC BY 4.0. Ver [catálogo](docs/compliance/VOICE_MODELS.csv) y atribuciones.
- OpenGL/WGL/GDI son interfaces de plataforma/controlador usadas por el visor, no un paquete aparte redistribuido por la suite.
- DejaVu: aviso histórico EDIE y posibles fuentes de bibliotecas; confirmar archivos reales y versión, respetar Bitstream Vera y otras licencias correspondientes.

## Cumplimiento de redistribución
Todo release debe contar con una revisión de fuentes correspondientes y avisos en su propia distribución. En particular GPL Character/Optimization, Qt/PySide6/Shiboken y componentes LGPL, FFmpeg principal y dentro de OpenCV, pygame-ce/SDL, autocommand vendorizado y componentes MPL como certifi/tqdm. Ver [plan exacto](docs/compliance/CORRESPONDING_SOURCE.md). No sustituir los avisos por esta tabla.

## Revisión directa de Alpha 0.23 (Windows y Linux)
Se auditaron ambos runtimes privados: 87 metadatos de distribuciones por plataforma (75 instaladas, 12 vendorizadas); RUNTIME_PACKAGES_023.csv y RUNTIME_LICENSE_FILES_023.csv contienen declaraciones y rutas SHA-256 observadas. No se infiere que todos sean permisivos. En Windows, PySide/Shiboken tienen metadatos multilicencia y sólo aviso comercial convencional en dist-info; no prueba licencia comercial. En Linux no se encontró texto convencional de esos dos paquetes en dist-info. LGPL/GPL son opciones a evaluar. Se recuperaron avisos de flatbuffers, pygame-ce, sentencepiece y tokenizers desde versiones exactas; pygame incluye LGPL 2.1 y 20 avisos de terceros de su sdist. Se recuperaron también sdists certifi/tqdm, código instalado coincidente. PROVENANCE.json registra URL y huellas. LICENSES/ contiene copias previas, no implica permiso global.
No hay runtimes de terceros, pesos ni grabaciones en el repositorio público ni en los nuevos instaladores pequeños. Los archivos de bloqueo en DVisualStudio_PORTABLE/desktop/online-*.json identifican los artefactos que obtiene directamente el usuario. El FFmpeg de instalación se fija a una etiqueta fechada, no a latest. Las bibliotecas no se reempaquetan ni se ofrecen desde el repositorio de DVisual. Para los instaladores privados previos no se declara cumplimiento todavía; deben cerrarse fuentes de Qt/PySide/Shiboken, FFmpeg (incluida su build OpenCV), SDL/pygame y componentes nativos/REDIST. Ver CORRESPONDING_SOURCE.md y AUDITORIA_ALPHA_023.md.
