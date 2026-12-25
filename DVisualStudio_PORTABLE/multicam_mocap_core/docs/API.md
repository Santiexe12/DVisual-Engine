# API y CLI

Una sola lógica: `mocap_core.api.MocapCore` y la CLI `mocap-core` hacen lo mismo. Una interfaz puede usar la API
en proceso o lanzar la CLI con `--events jsonl` (ver `examples/ui_client.py`).

## Pipeline (un solo comando)
```
mocap-core pipeline <sesion> [opciones]
mocap-core pipeline --video a.mp4 --video b.mp4 [--sessions-dir carpeta] [opciones]
```
API: `job_id = core.run_pipeline(sesion, opciones)`; `core.wait_job(job_id)`; `core.cancel_job(job_id)`.

| CLI | clave en la API | efecto |
|---|---|---|
| `--config x.toml` | `config` | sus claves se guardan en la sesión (no cambia cámaras ni capturas) |
| `--from etapa` / `--until etapa` | `from_stage` / `until` | rehace desde una etapa / se detiene tras ella |
| `--sync-method`, `--offset cam1=-0.1` | `sync_method`, `offsets_s` | sincronización |
| `--pattern p.json` | `pattern` | calibra con esta toma |
| `--calibration ses` / `--accept-setup` | `calibration`, `accept_setup` | usa otra calibración; confirma que las cámaras no se movieron |
| `--mirrored cam0` | `mirrored` | vídeos en espejo (calibración) |
| `--annotations`, `--instrument-profile` | ídem | contactos con el instrumento |
| `--rig`, `--rig-profile`, `--test-rig` | ídem | personaje destino o rig de prueba |
| `--format fbx/glb/canonical`, `--clip id`, `--out` | `format`, `clips`, `output_dir` | exportación |

Etapas: `sync → tracking → calibration → reconstruction → instrument → retarget → export`.
Las opciones se recuerdan en `manifests/pipeline.json`: basta repetir `pipeline <sesion>` para reanudar.
Para dejar de usar una opción recordada, edite o borre ese archivo.

Estado de cada etapa: `done`, `cached`, `partial`, `skipped` (no aplica), `blocked` (falta un recurso), `failed`.
Estado final: `succeeded` (salida 0), `partial` (3), `blocked` (5), `failed` (1), `canceled` (4).
El resultado incluye `capture_advice` (manos pequeñas o poco visibles) y queda en `logs/pipeline_report.json`.

| Falta | Qué hace el pipeline |
|---|---|
| cámaras | use `--video` |
| patrón / calibración | reconstrucción estimada (`metric: false`) |
| anotaciones | exporta solo el cuerpo |
| rig | formato canónico (`.motion.npz/json`); `--test-rig` genera uno llamado `rig_de_prueba.fbx` |
| Blender | rig bloqueado; exporta formato canónico (`partial`) |
| modelos / MediaPipe | seguimiento y dependientes bloqueados; la toma se conserva |

Con `--config` o sin él, cambiar filtros, instrumento, rig o exportación **no repite la detección**.

## Sin impresora ni pantalla para el patrón
`calibration_valid=false`. Captura, importación, sincronización, seguimiento, reconstrucción
`mono_estimated`/`multi_uncalibrated`, contactos y exportación funcionan. No hay triangulación ni medidas
métricas: las longitudes salen de proporciones supuestas o de `actor_height_m`. La captura nunca exige calibración.

## Otras órdenes
`capabilities [sesion]` → `camera_available`, `pose_model_available`, `hand_model_available`,
`calibration_valid`, `blender_available`, `supports_fbx`, `mjpg_avi`, `warnings` (con sesión añade
`session_state` y `valid_stages`; sin sesión `calibration_valid` es false).
`recover <sesion>` tras un cierre forzado. `config export [--session s] [--out x.toml]`,
`config validate x.toml`, `config import x.toml --session s`.
El resto (`devices`, `capture`, `import`, `mark`, `sync`, `track`, `pattern`, `calibrate`, `reconstruct`,
`annotate`, `edit`, `clip`, `rig`, `retarget`, `export`, `job`, `validate`, `inspect`, `models`, `doctor`): `--help`.

## Eventos y contratos
Con `--events jsonl`, stdout es una línea JSON por evento (`schemas/job_event.schema.json`), con un único
`job.terminal`. El pipeline es un solo trabajo (`stage: "pipeline"`); cada etapa emite `PIPELINE_STAGE` con
`details.pipeline_stage` y `details.status`. Las etapas internas emiten sus eventos con el mismo `job_id`.
Cancelar: `mocap-core job cancel <sesion> <job_id>`; lo ya publicado se conserva.
Versión de contratos: `schema_version` "1.0" (`schemas/`). `motion.npz` añade `frame_interpolated [F]`.
