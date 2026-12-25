# De la captura a la animación

## 1. Instalar (Windows 10/11 x64)
Python 3.11 x64 (python.org, instalación de usuario). En PowerShell, dentro de la carpeta del proyecto:
```powershell
.\tools\setup_windows.ps1 -Tracking -Models
```
Si PowerShell no permite ejecutar scripts, haga los mismos pasos a mano (no hace falta cambiar permisos):
```powershell
py -3.11 -m venv $env:LOCALAPPDATA\mocap-core\venv
$m = "$env:LOCALAPPDATA\mocap-core\venv\Scripts"
& $m\python.exe -m pip install --require-hashes -r requirements-tracking.lock
& $m\python.exe -m pip install --no-deps .
& $m\python.exe -m pip download mediapipe==0.10.21 --no-deps --only-binary=:all: -d wheel
& $m\mocap-core.exe models from-wheel (Get-Item wheel\mediapipe-0.10.21-*.whl)
```
Para exportar FBX instale Blender 4.5 LTS (gratuito, blender.org). FFmpeg es opcional (mejora la importación).

**Integridad y modo sin red.** `pip --require-hashes` comprueba cada paquete; los modelos se comprueban por
SHA-256 al cargarse. Con red: `pip download -r requirements-tracking.lock -d ruedas` y
`pip download mediapipe==0.10.21 --no-deps -d ruedas` y `pip download setuptools wheel -d ruedas`; sin red: `setup_windows.ps1 -Tracking -Models -Wheelhouse ruedas`.
Los modelos quedan en `~\.mocap_core\models` (o `MOCAP_MODELS`). El programa no abre puertos ni sube datos.

## 2. Colocar las cámaras para ver las manos
1. Plano medio: torso completo y **las dos muñecas** siempre dentro del cuadro.
2. Dos vistas frontales en diagonal y complementarias (una a cada lado, no juntas).
3. Luz sobre los dedos, desde arriba.
4. Instrumento completo visible. Evite ángulos traseros.
5. Después de calibrar **no mueva, reenfoque ni haga zoom**. Si ocurre: `calibrate <sesion> --revoke`.
6. Empiece con 2–3 s en postura neutra.
7. Si los dedos ocupan muy pocos píxeles (menos de unos 80 px por mano), grabe una toma aparte de las manos.

Son recomendaciones; dos webcams no garantizan posiciones exactas de los dedos.

## 3. Comprobar el equipo
```powershell
mocap-core capabilities
mocap-core devices list
mocap-core devices test --id <id0> --id <id1> --seconds 10 > diagnostico.json
```
Revise `effective_fps` y `frames_dropped`. Si hay descartes: 640×480, o una cámara por controlador USB.

## 4. Grabar y procesar
```powershell
mocap-core capture --config configs\low_cpu.toml --camera <id0> --camera <id1>     # Ctrl+C detiene
# una palmada visible en ambas cámaras sirve de referencia:
mocap-core mark <sesion> --camera cam0 --label palmada --frame 41
mocap-core mark <sesion> --camera cam1 --label palmada --frame 43
mocap-core pipeline <sesion> --rig personaje.fbx --rig-profile configs\retarget_mixamo.json --out animacion
```
El pipeline puede terminar `partial` (salida 3): lea `stages` para saber por qué.

Calibración (opcional, permite medidas en metros): `pattern create --out patron`, muéstrelo plano (impreso o en
pantalla), `pattern measure patron\pattern.json --square-mm <medida real>`, grabe moviéndolo ante ambas cámaras y
`calibrate <sesion> --pattern patron\pattern.json`. Luego `pipeline <toma> --calibration <sesion> --accept-setup`.

Guitarra: copie `configs\instrument_example.json` (mida su guitarra) y `configs\annotations_example.json`
(tiempos de sus acordes) y añada `--annotations mias.json --instrument-profile mi_guitarra.json`.

Clips: `clip set <sesion> --id acorde_am --type chord --start-s 1 --end-s 3 --fps 30`, y repita `pipeline <sesion>`.

Personaje: en Mixamo, descargue **FBX Binary, With Skin**. Solo use archivos `.blend` de origen conocido.

## Presets
| | `low_cpu` | `quality` |
|---|---|---|
| captura | 1280×720 | 1920×1080, controles fijos |
| inferencia | ancho 640, recorte de mano si falta | resolución completa, recorte siempre |

Opciones de `[tracking]`: `frame_stride` (también por cámara: `[tracking.cameras.cam1] frame_stride = 2`),
`inference_width`, `max_workers` (1 por defecto; 2 es más rápido si sobra RAM), `model_dir` (otro modelo),
`block_frames` (tomas largas van a disco). `[project] temp_dir` cambia la carpeta de temporales.
Con paso mayor que 1 los tiempos se conservan; los cuadros intermedios de la exportación quedan marcados en
`frame_interpolated`. La reconstrucción carga la toma entera en RAM: prefiera tomas de pocos minutos.
