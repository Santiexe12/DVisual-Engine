# multicam_mocap_core — tandas A a E

**Empiece por [docs/GUIA.md](docs/GUIA.md)** (instalar, colocar cámaras, grabar, exportar) y
[docs/API.md](docs/API.md) (pipeline, API, eventos). Resultados de pruebas: [TEST_REPORT.md](TEST_REPORT.md).
No está declarado listo para producción: falta comprobarlo en Windows, con webcams y con un personaje reales.

Núcleo sin interfaz. Procesa en local; la captura no requiere MediaPipe ni Blender.
Sin Blender, `retarget` y `export` terminan `blocked / BLENDER_MISSING`; lo demás funciona.

## Instalación en Windows 10/11 x64 (PowerShell, sin administrador)
Requiere Python 3.11 x64. FFmpeg (`ffprobe` en PATH) es opcional pero recomendable para importar.

```powershell
py -3.11 -m venv $env:USERPROFILE\mocap-venv
& $env:USERPROFILE\mocap-venv\Scripts\Activate.ps1
pip install -r requirements.lock
pip install --no-deps .
mocap-core doctor
python tools\verify_install.py      # sin cámaras: graba fuentes sintéticas, sincroniza y valida
```
No instale otra variante de OpenCV en el mismo entorno (todas exportan `cv2`).
Pruebas: `pip install pytest==9.2.0; python -m pytest -q`.

## Primera comprobación con sus webcams (pendiente de ejecutar en su equipo)
Cierre Zoom/Teams/Cámara, y active Configuración > Privacidad > Cámara para apps de escritorio.
```powershell
mocap-core devices list
mocap-core devices probe --id <id0> --id <id1>
mocap-core devices test  --id <id0> --id <id1> --seconds 10 > diagnostico.json
```
`test` graba en un temporal que borra al terminar. En `diagnostico.json` revise `effective_fps`,
`frames_dropped`, `negotiated` (formato real) y `sync.pairs`. Con dos cámaras en el mismo
controlador USB puede ser necesario bajar a 640×480. Elija un `backend` (msmf o dshow) por cámara.

## Flujo
```powershell
mocap-core capture --config configs\low_cpu.toml --camera <id0> --camera <id1> --events jsonl   # Ctrl+C detiene
mocap-core mark <sesion> --camera cam0 --label palmada --frame 41
mocap-core mark <sesion> --camera cam1 --label palmada --frame 43
mocap-core sync <sesion> --report
mocap-core validate <sesion>
mocap-core import --video a.mp4 --video b.mp4 --out sessions
mocap-core sync <sesion> --offset cam1=-0.120
```
`<sesion>` es la ruta impresa (o el `session_id` si está en `.\sessions`).

## Contrato
- **stdout**: un único documento JSON, o solo JSONL con `--events jsonl` (un error previo al trabajo
  sale como una línea `{"error": …}`). Mensajes humanos por stderr.
- **Salida**: 0 succeeded, 1 failed, 2 configuración/uso, 3 partial, 4 canceled, 5 blocked.
- **Eventos**: `schemas/job_event.schema.json`; un solo `job.terminal` por trabajo. `progress`
  puede tener `total: null`; `eta_s` siempre null en esta versión.
- **Detener / cancelar**: Ctrl+C (el segundo cancela); `--stop-on-stdin` (`stop`, `cancel` o EOF);
  `mocap-core job stop|cancel <sesion> <job_id>` desde otro proceso.
- **API**: `mocap_core.api.MocapCore` o las funciones del módulo (`examples/ui_client.py`).

| Contrato del encargo | Implementación |
|---|---|
| `probe_device`, `list_devices` | igual; devuelven dict (DeviceInfo/Capabilities) |
| `stop_recording` | devuelve el JobStatus final |
| `import_videos` | SessionInfo + `job_id`, `job_state` (bloqueante) |
| `start_job` | `sync`, `tracking`, `calibration`, `reconstruction`, `instrument`, `retarget`, `export` |
| `subscribe_events` | callback, o iterable si no se pasa |
| `export_animation` | igual; `rig` opcional si ya se hizo `retarget` |
| añadidos | `wait_job`, `add_mark`, `get_previews`, `validate_session`, `get_landmarks`, `get_skeleton`, `set_edits`, `get_edits`, `revoke_calibration`, `list_clips`, `set_clip`, `remove_clip`, `inspect_rig` |

## Artefactos
`capture/camN.avi` (MJPG) + `camN.timestamps.csv` + `camN.dropped.csv` + `capture_report.json`;
`sync/marks.json`, `alignment.json`, `pairs.npz`; `logs/jobs.jsonl`; `manifests/stages.json`.
Los importados conservan su contenedor. `*.partial.*` = no confirmado.

- **El sidecar manda.** El AVI es de FPS constante nominal y no representa los tiempos reales.
  `frame_index` es la posición en el vídeo escrito.
- Lectura de importados: OpenCV con `CAP_PROP_ORIENTATION_AUTO=1` (`width/height` ya rotados).
- `pairs.npz`: `camera_ids [C]`, `times_ns int64 [F]`, `frame_index int32 [F,C]` (-1 = ausente),
  `frame_time_ns int64 [F,C]`, `skew_ns int64 [F]`, `pair_valid bool [F]`, `pair_approximate bool [F]`.
  Solo se triangula con `triangulation_eligible=true` y dos o más cámaras presentes en la fila (`pair_valid` = todas).
- `t_alineado = scale * t_relativo + offset_ns`.

## Seguimiento (tanda B)
```powershell
pip install -r requirements-tracking.lock   # en lugar de requirements.lock
pip install --no-deps .
mocap-core models fetch --pose lite         # .task oficiales de Google (una sola vez, con red)
mocap-core models status
mocap-core track <sesion> --preset low_cpu --overlay --overlay-every 15
```
**Sin acceso a los `.task`** (respaldo, el que se ha probado):
```powershell
pip download mediapipe==0.10.21 --no-deps --only-binary=:all: -d wheel
mocap-core models from-wheel (Get-Item wheel\mediapipe-0.10.21-*.whl)
```
Extrae los modelos clásicos del wheel oficial, comprueba su SHA-256 y añade los metadatos de
normalización que exige la API Tasks. Pose usa el modelo *full* y manos el *lite*.
Los modelos se guardan en `%USERPROFILE%\.mocap_core\models` (o `--model-dir` / `MOCAP_MODELS`).

Opciones: `--stride N`, `--hand-roi off|fallback|always`, `--mirrored cam1`; en `[tracking]`,
`[tracking.cameras.camN] actor_hint = [x, y]` si hay más personas.

### Salidas `tracking/`
`camN.landmarks.npz` (lo asociado al actor), `camN.hand_detections.npz` (todas las detecciones de
manos), `metadata.json`, `quality.json`, `camN.overlay.avi` (opcional). Leer con
`core.get_landmarks(sesion, "cam0")`; formas y dtypes en `tracking/landmark_store.py`.

- Sin detección: `NaN` y `valid=False`. Predicción corporal poco visible: valor finito y
  `valid=False`. **Use siempre la máscara.**
- `xy` normalizado sobre la imagen **sin espejo**; píxeles: `u = x*W - 0.5`. `z` no es métrico.
- `world_model`: origen propio por cuerpo y por mano y por cámara; no sumarlos ni mezclarlos.
- Eje de manos: 0 = izquierda anatómica, 1 = derecha. Manda la muñeca corporal, no la etiqueta.
- `hand_instance_confidence` es siempre `NaN` (el SDK no la entrega).
- Cuadros saltados por `--stride`: estado 2, sin interpolar.

### Privacidad
MediaPipe está fijado en **0.10.32**: en sus binarios (y en 0.10.21/0.10.31) no aparece la dirección
de registro `play.googleapis.com/log` que sí está en 0.10.35 y posteriores. **No actualice sin
revisarlo.** En una ejecución de prueba en Linux no hubo ninguna conexión de red; en Windows no
se ha comprobado (puede vigilarse o bloquearse con el Firewall).

## Calibración sin impresora (tanda C)
Ambas cámaras deben ver a la vez una **tablet, teléfono o monitor aparte** con el patrón. Una webcam
integrada no puede ver su propia pantalla. Sin nada de eso, salte a la reconstrucción estimada.
```powershell
mocap-core pattern create --out patron          # pattern.png (pantalla), pattern.svg (impresión)
mocap-core pattern measure patron\pattern.json --square-mm 23.4   # mida con regla lo que se ve
mocap-core capture --camera <id0> --camera <id1> --duration 60
mocap-core sync <calib>
mocap-core calibrate <calib> --pattern patron\pattern.json --vertical-time-s 2
```
Muestre el PNG a pantalla completa sin deformar, con brillo medio y sin reflejos. Haga unas 25 poses
quietas de un segundo, cubriendo toda la imagen, a distintas distancias e inclinándolo hacia ambos lados.
En `--vertical-time-s` sosténgalo vertical y derecho: define el «arriba».
**Después no mueva, reenfoque ni cambie de resolución ninguna cámara.** Si lo hace:
`mocap-core calibrate <calib> --revoke` y repita. Si no es aceptable, termina en `CALIBRATION_INVALID`
con los motivos en `calibration/report.json` y no se publica `cameras.json`.

## Reconstrucción
```powershell
mocap-core reconstruct <toma> --calibration <calib>          # calibrada, metros
mocap-core reconstruct <toma> --height-m 1.75                # sin calibrar: estimada
mocap-core reconstruct <toma> --set cutoff_hand_hz=4         # cualquier opción de [reconstruction]
```
Tarda segundos y no repite la detección. La calibración nunca se busca sola: o es de la propia toma o
se indica. Para vídeos importados añada `--accept-setup` (usted confirma que es el mismo montaje).

| Modo | Qué es |
|---|---|
| `multi_calibrated` | triangulación en metros; lo que no ven dos cámaras se completa con el modelo, marcado |
| `multi_uncalibrated` | vista principal estimada; la otra solo presta manos ocultas |
| `mono_estimated` | estimación de una cámara, profundidad ambigua |

`reconstruction/world.npz`: 75 puntos (33 + 21 + 21) crudos y filtrados, `provenance_flags`
(0 ausente, 1 triangulado, 2 modelo monocular, 4 hueco corto interpolado, 8 contacto, 16 baja visibilidad,
32 otra vista, 64 manual), error de reproyección por cámara. `skeleton.npz`: 61 articulaciones, longitudes
constantes, cuaterniones `[x,y,z,w]` y `joint_state` (1 observado, 2 estimado, 4 interpolado, 8 mantenido,
16 por defecto, 32 giro supuesto, 64 contacto, 128 limitado). `quality.json`: resumen y transformaciones.
Espacio canónico: diestro, +X izquierda del actor, +Y arriba, +Z frente. A Blender: `(x, y, z) → (x, -z, y)`.

Correcciones: `mocap-core edit <toma> --edits correcciones.json` y volver a reconstruir.
```json
{"cuts_s": [12.4], "edits": [
  {"op": "drop_point", "joint": "left_hand_8", "start_s": 1.0, "end_s": 1.3},
  {"op": "set_point", "joint": "left_wrist", "start_s": 2.0, "end_s": 2.1, "xyz": [0.4, 0.3, 0.3]},
  {"op": "set_rotation", "joint": "head", "start_s": 3.0, "end_s": 3.2, "quaternion_xyzw": [0, 0, 0, 1]}]}
```

## Guitarra y contactos
```powershell
mocap-core annotate <toma> --annotations acordes.json --profile mi_guitarra.json
```
Copie `configs/instrument_example.json`, mida su guitarra y ponga `measurement_status: "measured"`.
Ejemplo de eventos en `configs/annotations_example.json`; intervalos `[start_s, end_s)`.
Dónde está la guitarra, de más a menos fiable:
1. marcadores ArUco pegados (`marker_layout`) o puntos marcados en dos cámaras calibradas
   (`instrument_pose` con `observations`: `nut_string_6`, `nut_string_1`, `bridge_string_6`, `bridge_string_1`);
2. `instrument_pose` manual (`matrix_from`), con `attach: "chest"` para que siga al torso;
3. `default_pose` del perfil: una suposición de actor sentado.

La corrección de la mano está limitada a 15 cm y 40°. Con una pose supuesta puede no bastar: el
resultado será `partial` con `CONTACT_UNREACHABLE` y el residuo en `instrument/report.json`. Mejore la pose de la
guitarra antes que subir `--set max_correction_m=0.4 --set hand_rotation_max_deg=120`.
El resultado va a `instrument/skeleton.npz`; la reconstrucción no se modifica. Los contactos salen de sus
anotaciones: **no prueban qué cuerda sonó**. Los acordes nunca se deducen del vídeo.

## Exportar a un personaje (tanda D)
Instale Blender 4.2 o posterior (recomendado 4.5 LTS) desde blender.org. Se busca en PATH y en
`C:\Program Files\Blender Foundation`; si está en otro sitio, defina `MOCAP_BLENDER` o use `--blender`.
```powershell
mocap-core rig inspect personaje.fbx --profile configs\retarget_mixamo.json      # comprueba los huesos
mocap-core clip set <toma> --id acorde_do --type chord_C --start-s 2.0 --end-s 4.4
mocap-core clip set <toma> --id reposo --type idle_seated --start-s 6 --end-s 9 --loop
mocap-core export <toma> --clip acorde_do --rig personaje.fbx --profile configs\retarget_mixamo.json --out exports
mocap-core export <toma> --clip reposo --out exports                             # reutiliza el rig
mocap-core rig make-test --out rig_prueba.fbx                                    # si aún no tiene personaje
```
Descargue el personaje de Mixamo como **FBX Binary**, «With Skin»; Blender no lee FBX ASCII. El clip `full_take` existe siempre.

Por clip se generan `.fbx`, `.motion.npz`, `.motion.json` (clip, ataques por cuadro, mapa de huesos, ejes)
y `.report.json` (calidad de la fuente, contactos, comprobación). Opciones: `--format glb|canonical`
(`canonical` no necesita Blender), `--save-blend`, `--include-mesh` (por defecto solo va el esqueleto).

- El archivo original no se modifica; se conservan nombres, jerarquía, longitudes y pose de reposo.
- Cada exportación se **reimporta y compara** hueso a hueso. Si difiere más de 2 mm o 0,5°, termina en
  `EXPORT_INVALID` y no se publica. En GLB solo se comparan posiciones: glTF redefine los ejes de hueso.
- Si hay contactos, se vuelven a resolver con las manos y brazos del rig. La guitarra mantiene su tamaño real y
  se recoloca según el torso; su pose por cuadro está en `.motion.npz` (metros, desde la pelvis en reposo).
- Raíz fija por defecto (`in_place`); `--root-mode root_motion` conserva el desplazamiento, escalado.
  La pelvis parte de su altura de reposo: siente al personaje colocándolo en la escena.
- Sin bucle se incluye el cuadro final. Con `--loop` se omite por ser igual al primero: el periodo es
  `cuadros / fps`, un cuadro más que la duración que muestra el FBX.
- Otro rig: copie el perfil y edite `bones` (nombres candidatos) u `overrides` (`"left_hand": "Mano_I"`, `null` para
  ignorar). Un nombre ambiguo es un error, nunca una elección silenciosa.
- Los dedos que el rig no tenga no se aplican y se avisa. No se ofrece BVH.

## Sincronización: qué garantiza cada método
| Método | Evidencia | Límite |
|---|---|---|
| timestamps (toma en vivo) | reloj común del proceso | hora de llegada, latencia por cámara sin medir; sin genlock |
| timestamps (importados) | ninguna | solo pares aproximados, resultado `partial` |
| markers | marcas visuales del usuario | ±1 cuadro aprox.; deriva solo con ≥3 marcas en ≥10 s |
| offset | declarado por el usuario | no verificado |

A 30 FPS, un error de un cuadro puede ser relevante para los dedos. Para medir el desfase real de sus
webcams, dé una palmada visible por ambas, márquela y compare el `offset_ns` resultante.

## Limitaciones conocidas
- Exportación comprobada con Blender 4.5.18 y 5.0.1 en Linux (paquete `bpy` de PyPI tras un envoltorio con la misma
  línea de órdenes), con un **rig de prueba generado**. Falta `blender.exe` en Windows y un personaje de Mixamo real.
- La reimportación se hace en Blender; no se ha abierto el FBX en un motor de juego.
- Rigs con huesos de torsión: esos huesos quedan en reposo.
- Solo se admite escala uniforme en el objeto del esqueleto y huesos que hereden rotación.
- Calibración y reconstrucción calibrada probadas **solo con escenas sintéticas**. En ellas el error de las manos
  crece con el ruido 2D: mediana ≈2 mm con 1 px, ≈9 mm con 5 px. Con webcams reales el modelo añade
  errores propios que esas cifras no incluyen.
- Mover una cámara tras calibrar no se detecta por metadatos, solo si muchos puntos dejan de coincidir.
- Con dos cámaras no se puede saber cuál de las dos observaciones falla.
- La inclinación de la cámara no se corrige en modo estimado salvo con `--vertical actor`, que supone el
  torso vertical.
- El esqueleto no separa el giro del antebrazo del de la muñeca, y la columna se reparte entre pelvis y pecho.
- Los contactos de rasgueo y pulsación son gestos generados a partir del evento, no captados.
- Los `.task` oficiales (`models fetch`) **no se han descargado ni probado**: el entorno de desarrollo
  bloquea ese sitio. Sin SHA publicado, el hash se fija en la primera descarga. Su convención de
  lateralidad no está verificada: se vigila en `quality.json` y no se asigna nunca solo por etiqueta.
- Sin material del actor con guitarra: oclusión por mástil, dedos pequeños y manos cruzadas no se
  han validado con imágenes reales.
- La identidad del actor es continuidad espacial por cámara, no reconocimiento; entre cámaras no se
  verifica hasta la tanda C.
- Si se cancela, se conservan las cámaras ya terminadas; la que estaba en curso se repite entera.
- Windows no permite distinguir con fiabilidad “ocupada” de “permiso denegado”: se informa
  `DEVICE_OPEN_FAILED` o `DEVICE_NO_FRAMES` con las causas posibles, no `DEVICE_BUSY`.
- Los esquemas JSON van dentro del paquete (`src/mocap_core/schemas/`).
- **Sin probar en Windows ni con cámaras físicas**: enumeración MSMF/DirectShow, negociación,
  bloqueo de controles y desconexión USB se verificaron solo con fuentes sintéticas o por código.
- Si un controlador bloquea `read()`, la sesión termina y avisa `HANDLE_NOT_RELEASED`; la cámara se
  libera al cerrar el proceso (una interfaz persistente debería lanzar la captura como subproceso).
- Los controles de exposición varían por controlador; solo `confirmed` significa aplicado.
- Sin correlación automática por audio/imagen (opcional en el encargo).
- Tras un apagado brusco quedan `*.partial.*` y estado `recording`; no hay recuperación automática.
- Identificador de cámara estable solo si el sistema expone la ruta del dispositivo (`stable_id`);
  cambiar de puerto USB puede cambiarlo: liste y confirme.
