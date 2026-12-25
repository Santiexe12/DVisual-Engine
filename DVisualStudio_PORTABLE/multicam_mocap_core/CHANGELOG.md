# Cambios

## 0.5.0 — Tanda E
- `pipeline`: de la toma a la exportación en un trabajo, con caché por etapa, reanudación y bloqueo solo de lo dependiente.
- `recover` (grabaciones interrumpidas), `capabilities`, `config export|validate|import`.
- Paso de cuadros por cámara, detecciones de tomas largas a disco, `frame_interpolated`, consejos de captura.
- `tools/setup_windows.ps1`, `tools/profile_session.py`, `tools/build_release.py`, guía y documentación de API.

### Limitaciones al cierre
- No probado en Windows (el script de instalación no se ha ejecutado) ni con webcams físicas.
- Sin calibración real con pantalla, vídeo real con guitarra ni personaje de Mixamo real.
- Modelos `.task` oficiales no descargados: probado con los modelos clásicos del wheel 0.10.21.
- Las manos dependen de que ocupen suficientes píxeles; con dos webcams los dedos pueden fallar.
- La reconstrucción carga la toma completa en RAM.
- `recover` recomprime la toma interrumpida y puede perder el último tramo aún no escrito.

## 0.4.0 — Tanda D
- Inspección y validación de rigs, perfil Mixamo de 65 huesos, retarget independiente de la pose de reposo.
- Contactos resueltos de nuevo con las proporciones del rig.
- Clips con bucle, FPS y raíz; exportación FBX/GLB/.blend con reimportación y comparación automática.
- Rig de prueba generado. El FBX sin malla conserva la pose de reposo original.

## 0.3.0 — Tanda C
- Patrón ChArUco (PNG/SVG) con medida obligatoria, calibración con pares reservados y rechazo motivado.
- Triangulación multivista con lente y consenso; modos calibrado, no calibrado y estimado con procedencia.
- Huecos cortos, atípicos, filtro de fase cero, esqueleto de 61 articulaciones con IK, correcciones manuales.
- Perfil de guitarra, anotaciones, pose del instrumento y solver de contactos.
- Invalidar una etapa invalida ahora las que dependen de ella.

## 0.2.0 — Tanda B
- Pose (33) y manos (21×2) por cámara, offline, cancelable, con caché por entradas/config/modelo.
- Actor único, asociación mano–muñeca, recorte ROI, espejo, métricas y overlay opcional.
- `models status|fetch|from-wheel`, `track`, `get_landmarks`, esquema `landmark_metadata`.
- MediaPipe fijado en 0.10.32 por privacidad.

## 0.1.0 — Tanda A
- Enumeración, sondeo con timeout y grabación de 1..N cámaras con cola acotada y descartes registrados.
- Sesiones, manifiesto con hashes, escritura atómica y bloqueo por sesión.
- Importación con PTS (ffprobe), rotación y detección de VFR.
- Sincronización por reloj, marcas u offset; pares uno a uno.
- API, CLI, eventos JSONL, esquemas y pruebas.

## Animation Studio Alpha 0.4 — Tanda A (overlay sobre Motion 0.5.0)
- Motor separado `mocap_core.animation`: proyecto con revisiones, timeline, biblioteca, mapeo y correcciones, API/CLI.
- Retarget y exportación reutilizan el núcleo y workers existentes; importación de acción rigged controlada.
- Instrumento: importación diferida de dependencias de marcadores y omisión segura de dedos no disponibles.
- Véanse docs/ANIMATION_A.md y docs/TEST_REPORT_ANIMATION_A.md. No incluye editor B ni modifica Character/launcher.

## Animation Studio Alpha 0.4 — Tanda B (overlay acumulativo A+B)
- Editor Tk de Animation accesible desde Motion, con launcher alternativo que comparte el venv.
- Visor OpenGL WGL/EGL: extracción única de geometría/skin por hash, actualización de matrices de A, cámara, marcadores/anclas, estado y fallback explícito.
- Biblioteca, timeline de cinco pistas con gestos y transporte, mapeo de rig, herramientas de keyframe y contactos/props, guitarra, exportación con revisión y fingerprint comprobados.
- Jobs fuera del UI, GL en hilo propietario y cancelación; salidas de evaluación pre-retarget para edición relativa; versión de caché actualizada. Sin dependencias nuevas.
- A sigue disponible por API/CLI. Ver docs/ANIMATION_B.md y docs/TEST_REPORT_ANIMATION_B.md. No se modificaron Character, launcher compartido ni manifiesto global; Alpha 0.3 no disponible para fusión.
