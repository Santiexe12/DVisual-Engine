# Face Map · Informe técnico de verificación / Verification record

Verificación original de la rama feature/face-map-performance-capture (antes de publicar Beta 0.31.0). Base 72db6caf339673bb25c18cdc05e2afbdd998a148. El árbol Git inicial 68edda0040114710a4cc779882207a4f74b2e28f coincide con los 1.309 archivos del origen. Las pruebas descritas corresponden a FF1–FF5 previos al empaquetado; no comprueban la instalación nativa.

## Evidencia y límites

Linux x86_64, Python 3.11, Qt 6.8.3 en ventana virtual, NumPy 2.4.6, OpenCV 4.14, MediaPipe 0.10.32 instalado, Blender 4.3.2 y Godot 4.8 estable. El SHA-256 del árbol de MPFB2 2.0.18, 2.422 archivos, coincide con upstream.lock.json. No se incluyen esos archivos ni los modelos de detección. Ver manifest.json.

| Caso | Resultado observado |
|---|---|
| T1 | Pasó el caso sintético de intención, orden inverso de índices, reflejo, oclusión indicada, pérdida, más de una cara, aceptación explícita y deshacer/rehacer. No mide cruces reales. |
| T2 | Pendiente. No había cámara física ni clip consentido con eventos etiquetados ni pesos .task locales registrados. No hay F1, precisión o recall medidos. |
| T3 | Pasó el fixture con ampliación 3→6→20, roles separados, duplicado, ángulo incorrecto, desenfoque, guardado con y sin imágenes y conflicto al guardar. Falta caracterizar EXIF, perfiles reales y umbrales en escenas adversas. |
| T4 | Proyección conocida de hm08. Mediana de medianas regionales NME inicial 0,00959293, final 0,00004022. Mediana reservada 0,00003807. Percentil 95 de los p95 regionales 0,00014628. El error de cada control conocido quedó por debajo de 0,09. Se corrigió un mínimo local de nose_size y se agregó la comprobación del signo y valor. La cámara y el modelo de la prueba son ideales. |
| T5 | Pendiente con sujetos reales. Las correspondencias anatómicas se aproximaron sobre hm08 y se inspeccionaron geométricamente. Falta contrastarlas con observaciones de los detectores. |
| T6 | CharacterCore generó el personaje y una revisión de ajuste con Blender y MPFB reales. Diferencia máxima centrada en anclas frente al cálculo previo de 0,00000114 unidades OBJ. Rig game_engine de 53 huesos, 0 pesos negativos y 0 vértices sin peso en el informe. La importación de editor de Godot reprodujo 81 muestras en 4 s. A los 3 s cambiaron los huesos de cabeza e índice y se activaron cuatro morphs, blink, smile, surprise y mouth_open. La prueba directa inicial usaba ImporterMeshInstance3D y falló. Se corrigió el procedimiento para verificar MeshInstance3D y el estado aplicado. Ver face_map_godot.gd. |
| T7 | Pasó una secuencia numérica con ambos lados, hueco largo, normalización, apertura y flexión, exportación y lectura Facial, conservación de raíz Motion y bloques temporales. La vista 3D cambió con los datos sintéticos. No se midieron jitter, pérdida, FPS ni latencia con cámara. |
| T8 | Pasaron rechazos dirigidos de JSON duplicado/no finito, NPZ de objetos, recorrido de ruta, enlace, exceso de tamaño, registro de modelo incorrecto, rig distinto y conflicto. Se comprobó cancelación con trabajo simulado, reapertura y migración en memoria 1.0→1.2. Faltan interrupción nativa del worker y disco lleno. |
| T9 | Qt fuera de pantalla en español/inglés, acceso Amateur/Profesional, 3/6/20, edición reflejada, deshacer, reapertura y resolución de tres entradas. Se corrigió la colisión con QPaintDevice.metric. Se verificaron el ajuste de tres vistas desde Qt y el registro local del GLB en Project Hub. Se comprobó una capa UV con tres vistas sintéticas sobre una malla real. No se ejecutó un flujo humano completo ni instalador nativo. |

El GLB sintético de prueba tiene SHA-256 5a06438f540d878aa3a82b82f9479262ff7613f1ba0a34c66e45f5118fd463aa. La base MakeHuman Community es CC0-1.0. Las señales de movimiento son sintéticas. El archivo se obtuvo antes de ampliar el catálogo. Tras la ampliación se verificaron por separado la receta anterior sin cambios, el ajuste sintético de 20 controles con 46 archivos de targets y una tercera revisión de prueba con profundidad nasal, desplazamientos independientes de ojos y oreja. Desviación máxima centrada respecto de la predicción de 0,00000060 unidades OBJ. No se repitió el ciclo de exportación completo.

## Reproducción dirigida

En DVisualStudio_PORTABLE, con los entornos preparados, selecciona el bloque afectado. TEST_MPFB apunta al directorio verificado que contiene data/3dobjs/base.obj. Ajusta PYTHONPATH según el sistema. Los scripts de integración necesitan una carpeta de prueba vacía, sin proyectos personales.

```bash
export PYTHONPATH="$PWD:$PWD/multicam_mocap_core/src:$PWD/character_core/src"
export QT_QPA_PLATFORM=offscreen
T=multicam_mocap_core/tests
python -m unittest discover -s "$T" -p face_map_checks.py -k T1
python -m unittest discover -s "$T" -p face_map_checks.py -k T3
python -m unittest discover -s "$T" -p face_map_checks.py -k T4
python -m unittest discover -s "$T" -p face_map_checks.py -k T7
python -m unittest discover -s "$T" -p face_map_checks.py -k T8
python "$T/face_map_ui.py" "$QA_DIR"
python "$T/face_map_integration.py" "$QA_DIR"
```

Para la comprobación Godot usa una carpeta de proyecto de prueba con project.godot. Copia allí result/FaceMap.glb y face_map_godot.gd. Ejecuta desde esa carpeta `godot --headless --import` y después `godot --headless --script face_map_godot.gd`. El script está ligado a los nombres y poses del fixture game_engine.

## Pendientes de ingeniería / Known gaps

- La captura admite una persona. El seguimiento del puntero usa intención explícita, estabilidad, distancia, máscaras conservadoras y revisión. Falta validar oclusión y lateralidad en escenas reales, seguimiento de contornos continuos y gesto configurable de confirmación. Por seguridad se descartan observaciones dudosas. La corrección de orejas y sienes es manual. No se ha validado la estimación métrica ni la calibración de lente en la ventana.
- El ajuste usa un prior hacia los parámetros iniciales y comparación de residuales. La geometría de zonas ocultas sigue limitada. La capa UV usa una máscara geométrica y tolerancias heurísticas. Requiere revisión manual. El informe NME no constituye un porcentaje de parecido.
- La monitorización muestra una nube de puntos deformada y trazos de dedos. La calibración usa una toma temporal y su percentil 98. Los seis retratos expresivos se conservan separados, sin inicialización automática de rangos. Faltan el ajuste fino individual de pinza y torsión, la revisión exhaustiva de ejes y los registros de movimiento físico. Los morphs compuestos no dan control ocular independiente. No se exporta audio aquí. Límite actual de 36.000 muestras. El spool acota la captura, pero la finalización y exportación aún materializan matrices en memoria.
- La UI muestra RSS y pico del proceso en plataformas compatibles y estima latencia hasta dibujar. Faltan presupuesto agregado con procesos hijos, pruebas físicas de 4 GB, validación de Windows, instaladores y recuperación tras fallos externos. No se ha certificado ninguna cifra de rendimiento. Los modelos de Google requieren verificar individualmente licencias y huellas antes de distribuirlos.
- **English**. The tests use synthetic observations with real MPFB2/Blender generation and Godot editor import. Camera inference, human accuracy, occlusion, handedness, real pinch and gaze, physical performance on 4 GB, Windows and installers remain unverified. The live view is a deformed point cloud with hand lines. Expression photos are separate from timed calibration. UV output requires review. Some targets are compound. The direct exporter uses the in-memory take. No biometric recognition or automatic upload is involved.


## Internal 31.2 · Face Map

The session stores visual ink (paint v2, 1–160 samples), a forehead edge and reversible region clears separately from landmark corrections. Previous v1 records remain readable. One view can hold 128 visible strokes. A clear preserves the underlying history. The existing 10,000-event session limit and 16 MiB anchor document limit still apply. Save a new revision explicitly. Use 31.2 or later to reopen new projects.

A single triangulation of the reference is shared by the overlay and inverse fingertip projection. New automatic references include 52 additional XY samples. Older views use the available landmarks. Triangle weights are cached in memory. The estimated upper margin extends up to 0.48 reference widths. Pose changes beyond 64° yaw or 44° pitch from the reference suspend projection. Face loss, ambiguous hands and large jumps stop the current segment without bridging the gap. This is an image-space approximation. Physical contact and hidden skin cannot be measured by this overlay.

Linux, OpenCV 4.14, Qt offscreen. The updated face_paint_checks covers overshoot, short strokes, pose, detector jitter, hand obstruction, loss, geometry-only round trip, mixed v1/v2, clear/undo and fit isolation. face_paint_ui drives mirror drawing, photo edge exit, manual forehead edge, explicit adjustment, synthetic camera packets and tracking recovery. face_map_ui covers ES/EN and 3/6/20. Real camera behavior, Windows, limited-memory hardware and end-to-end Blender fitting were not retested for this patch.

## Earlier regional brush checks (31.1)

The reference stores one edit per accepted stroke in the existing revision history.
Each optional paint record identifies the region, radius and up to 160 unmirrored pixel coordinates.
The limit is 128 accepted strokes per view. When a reference is replaced the old strokes
are filtered by its image digest. No brush data is sent to an external service.

- `tests/face_paint_checks.py` exercises local edits, mirrored-side isolation, undo/redo,
  geometry-only reload, transformed synthetic hand input, interruption and wrong-zone rejection.
  Pass an isolated neutral Character project path for the optional integration test.
  This test creates a real revision in that project.
- `tests/face_paint_ui.py` drives Qt pointer events in mirror mode, plus review, mode changes,
  switching views and access to the individual point editor.
- Linux checks used Qt 6.8.3 offscreen, OpenCV 4.14, Blender 4.3.2 and verified MPFB2 2.0.18.
  The synthetic reference changed mouth_width by 0.02912 and the generated character
  advanced from revision 1 to 2. A separate Qt walkthrough checked creation plus automatic
  fitting and reopening saved geometry from Motion. The real desktop camera, device-specific
  lag, lighting, Windows and 4 GB memory behavior remain unverified.
