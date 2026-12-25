# Contrato v1 — Facial F1

## Proyecto
`project.json`: schema=1, history=[UUID hex32], cursor entero. `revisions/<id>.json`: schema=1, settings (fps racional como texto, audio_offset_s, face_offset_s, intensity, mouth_mode, cuts, channel_controls), assets por rol (path relativo `assets/<sha256>.<ext>`, sha256, bytes, name). Operaciones atómicas con bloqueo de sesión existente; compare-and-swap de índice, historial anterior conservado. Undo/redo mueve cursor; edición tras undo inicia rama nueva sin borrar bytes de fuentes. Assets nombrados por hash, verificación SHA-256 al consumir, no se escribe a fuente. No copiar archivos externos vinculados automáticamente: elija GLB autocontenido / .blend con recursos empaquetados. Límites: 4 GiB por asset, 16 MiB JSON, 10.000 revisiones, 1 h, 120.000 muestras, 256 canales, 2 M claves/transformaciones por exportación. JSON estricto (duplicadas/no finitos); rutas resueltas dentro del proyecto. No pickle/eval ni autoejecución de scripts .blend.

## NPZ
`track.npz` / `evaluated.npz` / `curves.npz` (comprimido NPZ, allow_pickle=False, validación de integridad de headers, límite de expansión 256 MiB):
| array | dtype y dimensiones | semántica |
|--|--|--|
| times_ns | int64[N] | ns desde origen local, creciente estrictamente, no duplicados. Captura origen = primer PTS / primera llegada, origen original en metadata. Evaluado: reloj racional uniforme desde cero. |
| channels | unicode[C] | nombres únicos originales Face Landmarker o visemas semánticos authored. `_neutral` se conserva como categoría, no morph. |
| weights | float32[N,C] | 0..1 finito, magnitud normalizada. La pista raw conserva scores observados originales, pista track resta mediana neutral por canal y escala a rango residual. |
| confidence | float32[N,C] | calidad heurística 0..1, no probabilidad de identidad ni confidence de detector que no la exponga; authored cues usa confidence del usuario. |
| state | uint8[N,C] | 0 LOST (weight/confidence=0, no observación), 1 OBSERVED, 2 INTERPOLATED, 3 AUTHORED (audio/cue/off). |
| flags | uint8[N] | bitfield: 1 no face, 2 dark, 4 out-of-frame, 8 small, 16 landmark anomalous (baja textura o presencia baja si disponible). No clasificador de oclusión; pérdida/sospecha heurística. |
| head_quat_xyzw | float32[N,4] | rotación cámara extraída de matriz 4×4 mediante polar/SVD, normalizada, signo continuo, relativa al neutral; identity cuando inválida. No traslación. |
| head_valid | bool[N] | validez de rotación. |
| landmarks | float32[N,L,3] opcional | MP x/z unidades de anchura imagen, y corregido por aspecto, centrado en nariz y dividido por ancho rostro. Cero cuando perdió detección. No confundir con morph scores. |
| metadata_json | uint8[M] | JSON UTF-8 {schema:1, metadata:{model, profile, timing, resolution, source_origin_ns, source_mirrored, neutral_baseline, head_space, etc.}} |
La calibración requiere al menos 3 muestras válidas y ≥60% en tramo neutral 1–3 s. Huecos con extremos válidos de longitud total ≤160 ms interpolados con estado 2 y confidence reducida; hueco largo perdido. EMA adaptativo por zona y dt: ojos/labios rápido, cejas y cabeza suave; cambios grandes elevan respuesta. El resample no extrapola y solo interpola tramos con extremos válidos ≤200 ms. En exportación los samples LOST se llevan a neutral definido por perfil; explícito, no inventa expresión. PTS estrictos con FFprobe, decoder FFmpeg orden presentación frame a frame, conteo exacto y timestamps reales; rechaza ausencia/duplicado (no FPS teórico). Monitor cámara reloj host. Los landmarks opcionales y sampleo están acotados.

## Mapeos
`rig.json` propio de inspección: meshes (name, data_name, vertices, materials, rest, shapes: name/min/max/max_delta), armatures (bones, parent, rest), clips (per-owner, active o NLA, frame range), actions y FPS. Si existe rig.json de Character se compara con geometría actual como evidencia. Fingerprint SHA-256 canónico de meshes y armatures; incluye rangos/deltas/rest. Hash del asset completo (incluye clip/materiales) en proyecto.
`mapping.json`: schema 1, fingerprint, confirmed, entries, ambiguous, status (mapped/missing/ambiguous), coverage por zona, head_enabled. Entrada shape:
```json
{"kind":"shape","mesh":"body","shape":"blink","channels":["eyeBlinkLeft","eyeBlinkRight"],"combine":"max","scale":1.0,"sign":1,"offset":0.0,"min":0.0,"max":1.0,"origin":"morph combinado verificado"}
```
Entrada bone manual (ejemplo, **solo si** el nombre/eje/rango son inspeccionados y confirmados en el rig real; no inventar hueso):
```json
{"kind":"bone","armature":"Rig","bone":"JawControl","axis":"X","verified_axis":true,"channels":["jawOpen"],"combine":"max","scale":0.35,"sign":-1,"offset":0.0,"min":-0.4,"max":0.0,"origin":"Eje local X y rango radianes comprobados manualmente","head":false}
```
Se aplica offset + sign × scale × combinación max/media/suma de canales con clamp; hueco sin datos usa offset. Rotaciones de huesos son aditivas sobre pose corporal en eje local. No se mueven huesos raíz/torso; cabeza/cuello solo consentimiento manual explícito. No se usa automáticamente quaternion de cámara. Los morphs combinados no fingen independencia. La normalización suma visemas ≤1; mouthClose/bilabial atenúa jawOpen y eyeBlink atenúa eyeWide. Si no existen destinos de voz activa, GLB no se anuncia como sincronización labial; export canónico disponible.

## Audio y timeline
`cues.json` schema 1, transcript texto opcional, cues [{start,end,label,confidence,origin}], segundos relativos al audio original. Intervalos no solapados, ≤1h, crossfade ±45ms. No reconocimiento fonético. Fuente WAV y PCM mono derivado. Offset audio/cara en segundos respecto a reloj común; FPS racional, cortes son intervalos conservados. Evaluación primero en reloj fuente, después concatena cortes. Audio_aligned WAV y cues_aligned JSON reflejan offset/cortes/duración salida; originales y original PCM siguen disponibles. Para tramo extendido, silencio y neutral fuera de fuente. Voice en formatos no soportados va aparte.

## Blender
Worker propio con runner existente (proceso por tarea, autoexec deshabilitado). Selección de clip explícita; sampling y bake a FPS racional, GLTF SCENE export y unión de samplers/nodos en una única animación GLB sin modificar buffers binarios. Muestras antes/después incluyendo extremos; tolerancia weights ≤0.01, cuerpo matriz world ≤0.01 unidades, tiempo ≤1 frame. Compara deltas de morph, movimiento de vértices evaluado con amplitud real y materiales de malla facial. Comprueba huesos no editados; si el bake de constraints o geometría no coincide, rechaza. Nombres alternativos que Blender asigna al objeto al reimportar se registran, se busca la malla de datos exacta y única. FBX es intento secundario y solo se publica si pasa las mismas comprobaciones. La malla y acciones originales nunca se pisan.

## Extensión compatible F2 (schema 1)

- `assets.edits`: JSON {schema:1, keys:{canal:[[segundo,peso],…]}} validado (orden creciente, 0–1, máx 20.000 claves). Segundo en reloj común sin cortes, no tiempo del WAV. Interpolación lineal entre claves, fuera de ellas se conserva la pista; una clave aislada afecta el instante más cercano. Canales off prevalecen. Las correcciones de exclusión de visemas/cierre/apertura se aplican una vez después de mezcla y claves.
- `editor_silence`: intervalos en reloj común sin cortes, silencian PCM y articulación procedente de audio/cues; las expresiones de vídeo/mano se mantienen. Exportación incluye `keys_source.json`, silencios y clip en report.
- `editor.clip`: clip seleccionado; `editor.body_attachment`: datos de incorporación estricta del clip externo. `assets.character_source` y `assets.body_source`: referencias inmutables de las fuentes cuando se adjunta clip; target es derivado .blend.
- `headRotationX/Y/Z`: magnitudes normalizadas por π derivadas de vector de rotación con signo del cuaternión neutral-relativo. Se permite únicamente asignación explícita a huesos de cabeza/cuello, eje y origen verificados, perfil head_enabled; el signo se recupera del cuaternión. No se adivinan ejes ni se aplica automáticamente; ausencia de detección no implica rotación conocida. Rango/escala/signo/offset en radianes.
- Vista: extracción real una vez por target+clip, presupuesto 160k vértices/280k triángulos/180 MiB, hasta 4096 muestras de matrices. Morphs relativos y máscara de grupos, skin lineal y base material, aproximación de modificadores no armature/volumen con avisos. Los GLB de exportación se hornean con F1, no con el visor.
