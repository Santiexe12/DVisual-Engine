# Verificación de Alpha 0.23 — edición open source
Fecha: 25/12/2026, Colombia. Esta verificación es exclusiva del nuevo canal online. No utiliza las pruebas previas como resultado del candidato.

## Fuente y licencia
- LICENSE raíz copiado byte a byte del texto GPLv3 conservado; LICENSE_SCOPE.md declara GPL-3.0-or-later autorizado y preserva excepciones de terceros.
- 67/67 registros de recursos del inventario ASSETS_VERIFIED_023.csv coinciden en tamaño y SHA-256.
- 474 fuentes Python sin errores de sintaxis antes de añadir test_online_locks.py; el test adicional se ejecutó con éxito. 3/3 pruebas Media Studio sin pistas históricas: restauración, rechazo de pista ausente y audio local PCM silencioso. 3/3 tests del lock: versiones y orígenes, rechazo de caché alterada y nombres inseguros.
- Escaneo de extensiones y rutas: no runtimes, DLL, ejecutables, ruedas, audio, modelos de IA ni copias de referencia Zombodia en el repositorio. No se localizaron patrones comunes de claves en los archivos textuales revisados; no sustituye una auditoría del historial antiguo. La UI Fluid verificó las 20 utilidades EDIE/D’evil accesibles, sin certificar cada operación sobre un juego real.
- Los antiguos inventarios de runtime se mantienen como evidencia histórica; las dependencias se descargan directamente, no se redistribuyen en el nuevo paquete.

## Linux
Ubuntu 24.04 usuariospace aislado (x86_64), Xvfb X11 1280x800. Se desempaquetó el .deb **final** mediante dpkg, validó la entrada .desktop y ejecutó la preparación privada desde caché local de los artefactos upstream exactos (hash/tamaño verificados; no se simuló la instalación). Se instaló realmente CPython y las 73 ruedas, pip check sin requisitos rotos, FFmpeg de etiqueta fechada. Se generaron 28.870 hashes locales. Preflight 6/6 PASS, diagnóstico completo 18/18 PASS: intérprete, Qt, Tk, NumPy/Pillow, conversión WAV→FLAC, identidad Linux, OpenCV/MediaPipe, PyTorch CPU/Pocket TTS, Workspace Fluid y nueve estudios. Se abrió una ventana X11 visible con WM_CLASS io.dvisual.Studio y cerró normalmente (código 0). Informe real: verification-open-023-linux.json.
- Se detectó un marcador SHA sin sustituir en el primer build, se corrigió y añadió guardia de build; fallo inicial de Tk por display de pruebas ocupado, se repitió con un Xvfb independiente; bloqueo del dominio Windows de PyTorch corregido y se reconstruyeron los dos instaladores.
- Se probó una descarga HTTPS real mediante el mismo descargador para una rueda exacta, y rechazo de caché corrupta. El conjunto completo de descargas se comprobó con caché, no se ensayó de extremo a extremo por Internet.
- Se probó la apertura/cierre X11, no la experiencia completa del gestor gráfico de paquetes, el asistente de progreso online, Cinnamon/GNOME, desinstalación ni hardware. Linux es una Alpha de prueba, no una certificación de producción.

## Windows
Construcción de 3 lanzadores propios y Setup gráfico, 0 errores de parser en script principal, worker, wrapper y lanzador. ZIP/CRC, cadena de SHA-256 y 961 archivos del payload verificados. Se verifican cabeceras PE propias; el payload no incorpora runtime. 73 ruedas y dos artefactos nativos fijados, incluido PyTorch en su dominio real. Se revisó la lectura del estado de descarga para permitir sustitución atómica sin bloquear el archivo.
**No se ejecutó Setup en Windows nativo.** No dar por aprobado el arranque, descarga completa, accesos directos, anclaje o cierre en Windows. El ZIP se entrega como candidato en la carpeta de validación. Es obligatorio comprobarlo localmente antes de anunciar ese instalador como apto para descarga general.

## Límites
No certificación de compatibilidad física con 4 GB, GPU/cámaras/micrófono/audio físico, Blender/Godot o síntesis de voz con pesos externos. Ningún binario está firmado. No se declara cerrado el permiso para redistribución offline de todos los binarios de terceros; se elimina esa redistribución del canal público. No se efectuó publicación en GitHub.

## Artefactos exactos
- DVisual-Studio-Alpha-0.23-Linux-amd64.deb: `6d1dbab9b2a46ed9bcb39c6a1ec31f1691e50469dcbbe9abf59fb5e43a6b01fd` (3,851,916 bytes)
- DVisual-Studio-Alpha-0.23-Windows-x64-Candidate.zip: `6586ecc5267d92da43cf90b0d5f942bb698b0e248e570272e6dba42895575a02` (5,349,878 bytes)
