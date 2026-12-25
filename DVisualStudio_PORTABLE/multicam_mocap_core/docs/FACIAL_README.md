# D'Visual Studio — Facial F1 + F2 / Alpha 0.5
**Overlay acumulativo sobre Alpha 0.4.** No sustituya toda la suite. Descomprima el overlay en la carpeta que contiene DVisual_Studio. No instala ni modifica los otros tres módulos. La cuarta entrada del launcher se reserva al fusionador; entrada autónoma: `multicam_mocap_core/ABRIR_FACIAL.bat`.

## Instalación local y privada
- Windows: tener Python 3.11 x64. Si falta el venv, el BAT Facial solicita permiso para crear el entorno compartido e instalar únicamente el lock de Animation; también se puede instalar Motion previamente. Se reutiliza exactamente `%LOCALAPPDATA%\mocap-core\venv`. Para inferencia, desde la carpeta multicam_mocap_core, ejecutar explícitamente:
  `"%LOCALAPPDATA%\mocap-core\venv\Scripts\python.exe" -m pip install --require-hashes -r requirements-tracking.lock`
- No hay dependencias nuevas frente a ese lock. Para edición/importación de curvas no se necesita MediaPipe/modelo, y para exportación GLB se requiere Blender 4.2 o posterior (4.3.2 verificado). FFmpeg y FFprobe locales en PATH son necesarios para vídeo/audio; no se abren URLs como entrada. Instalar binarios desde sus proveedores oficiales. Se acepta `--blender`, `--ffmpeg`, `--ffprobe` donde se indican.
- El Face Landmarker *no* está incluido. Descargar manualmente, solo si el propietario lo desea, el [modelo oficial](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task). Verificar SHA-256 de la revisión probada: `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff`. Revisar licencias/condiciones del [modelo y tarea](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker); no se presume permiso de redistribución. Código MediaPipe Apache-2.0; no equivale automáticamente a licencia de pesos. La instalación requiere nota de licencia/procedencia y registra hash, tamaño y versión.
- Sin descargas automáticas, telemetría, solicitudes de red, reconocimiento de identidad ni clasificación de emociones. Solo datos locales.

## Primer flujo de trabajo
Con la consola CMD en multicam_mocap_core. Las rutas son ejemplos, pueden tener espacios, tildes y llaves. El BAT sin argumentos abre Facial Studio (F2); con comandos mantiene la CLI de F1. Para ayuda: `ABRIR_FACIAL.bat --help`. Consulte `FACIAL_F2_GUI.md` para el editor.
```bat
ABRIR_FACIAL.bat diagnose
ABRIR_FACIAL.bat install-model "C:\modelos\face_landmarker.task" "C:\facial\model" --sha256 64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff --provenance "Google MediaPipe Face Landmarker float16/1" --license "Términos del modelo revisados por el propietario"
ABRIR_FACIAL.bat create "C:\facial\actuacion"
ABRIR_FACIAL.bat import-video "C:\facial\actuacion" "C:\videos\toma.mp4"
ABRIR_FACIAL.bat track "C:\facial\actuacion" "C:\facial\model" --profile low_cpu --neutral 2
ABRIR_FACIAL.bat import-audio "C:\facial\actuacion" --embedded
ABRIR_FACIAL.bat map-target "C:\facial\actuacion" "C:\personajes\character.glb"
ABRIR_FACIAL.bat status "C:\facial\actuacion"
ABRIR_FACIAL.bat map-target "C:\facial\actuacion" --accept
ABRIR_FACIAL.bat align "C:\facial\actuacion" --fps 30000/1001 --mouth video
ABRIR_FACIAL.bat evaluate "C:\facial\actuacion"
ABRIR_FACIAL.bat export "C:\facial\actuacion" "C:\facial\salida_nueva" --format glb
```
El inicio de la grabación debe contener 1–3 s con cara visible, neutral y suficiente luz; en caso contrario repetir toma. `--source-mirrored` solo si el **archivo origen** está invertido horizontalmente; una futura preview espejo no modifica anatomía. `--landmarks` almacena landmarks normalizados opcionales; para actuaciones largas no usarlo. `low_cpu`: 320×240 y máximo nominal de 15 muestras/s; `quality`: 640×480 y 30; ambos decodifican cuadros secuencialmente y seleccionan por PTS. No se guarda todo el RGB; cola de decoder máximo dos cuadros y timeout. Face Landmarker VIDEO, un motor residente por trabajo.

### Cámara
```bat
ABRIR_FACIAL.bat devices
ABRIR_FACIAL.bat capture "C:\facial\actuacion" "ID_EXACTO" --seconds 12 --monitor-model "C:\facial\model"
ABRIR_FACIAL.bat track "C:\facial\actuacion" "C:\facial\model"
```
Solo una cámara seleccionada; no sustituye otro ID. El monitor opcional presenta calidad/categorías por callback (CLI: estado textual). Grabación MJPG y sidecar de llegada monotónica, no tiempo de exposición de hardware; sin micrófono integrado. Voz se importa aparte. Subproceso de cámara aislado; Ctrl+C cancela sin incorporar parciales y termina el proceso incluso si hay un controlador bloqueado. Para importación Motion, seleccionar el AVI/video y su `*.timestamps.csv` mediante `import-video ... --timestamps ...`: nunca se escribe en la sesión Motion. Si el reloj sidecar no coincide con PTS del contenedor, no se presume offset de audio.

### Voz y edición no destructiva
```bat
ABRIR_FACIAL.bat import-audio "C:\facial\actuacion" "C:\voz\voz.wav"
ABRIR_FACIAL.bat align "C:\facial\actuacion" --mouth energy --audio-offset 0.24
ABRIR_FACIAL.bat evaluate "C:\facial\actuacion"
```
Offset positivo retrasa voz respecto a imagen; offset de cara independiente `--face-offset`. PCM auxiliar mono 16 kHz/16 bit; conserva fuente original. Lee WAV o formatos locales indicados por FFmpeg. Energía RMS 20 ms, VAD heurística y ataque/release; **no reconoce fonemas**. El modo video usa la boca observada, sin modificarla automáticamente por audio. Las cejas y ojos nunca son controlados por audio. Los cues se crean a mano escuchando el audio y consultando la transcripción; no ASR ni voz sintetizada. Ejemplo `FACIAL_CUES_EXAMPLE.json`; las etiquetas A/E/I/O/U, MBP, FV, S, REST son distintas. V en español suele ser bilabial y se asigna a MBP; FV es labiodental explícito. No usar timings de ejemplo para la voz propia.
```bat
ABRIR_FACIAL.bat import-cues "C:\facial\actuacion" "C:\voz\cues.json"
ABRIR_FACIAL.bat align "C:\facial\actuacion" --mouth cues --audio-offset 0.1
ABRIR_FACIAL.bat align "C:\facial\actuacion" --cuts "C:\voz\cortes.json" --controls "C:\voz\canales.json"
ABRIR_FACIAL.bat evaluate "C:\facial\actuacion"
ABRIR_FACIAL.bat undo "C:\facial\actuacion"
ABRIR_FACIAL.bat redo "C:\facial\actuacion"
```
Cortes JSON: lista de intervalos retenidos ordenados, p. ej. `[[0,2.3],[4.1,7]]`. Controles JSON ejemplo: `{"jawOpen":{"source":"energy","intensity":0.65},"eyeBlinkLeft":{"source":"video","intensity":1.0},"mouthPucker":{"source":"off","intensity":0}}`. Fuentes video/energy/cues/off; solo boca y mandíbula aceptan audio. Cambiar settings invalida una evaluación previa, no la fuente. `evaluate` reconstruye. Visemas no mapeados se señalan. No presenta un único morph de boca como sincronización fonética.

### Rig real, confirmación y clips corporales
`inspect archivo.glb` muestra mallas, formas, rangos reales, huesos/reposo y clips. `map-target` guarda propuesta no confirmada. Examine la cobertura y las ambigüedades; `--accept` confirma correspondencias exactas (ambiguas siguen sin asignar). Alternativamente copie/edit el JSON de mapping que muestra status (ruta relativa en assets), conserve fingerprint, y use `map-target proyecto --profile perfil.json`. No se autoriza un rig con cero destinos. `rig.json` adjunto se conserva y compara como evidencia, no sustituye inspección Blender. Ejemplo del tipo manual en FACIAL_CONTRACT.md. Cuando cambie rig, reevaluar. 
- Character existente: cinco morphs reales `smile, surprise, frown, blink, mouth_open`, combinados donde corresponda. No prometen independencia izquierda/derecha ni cinco vocales.
- Rig con claves tipo ARKit o visemas distintos (incluye aliases Meta compatibles) permite controles separados. Ambigüedad de mallas se resuelve explícitamente. Hueso facial requiere nombre/eje local/rango en radianes manualmente verificados; no se asigna cuello/cabeza sin autorización. La rotación de cabeza se registra como quaternion; no se transfiere automáticamente al combinar el cuerpo.
- Para Animation, exportar el clip corporal como GLB/FBX desde el flujo existente y usarlo como rig. `inspect` muestra nombres de pistas (no confundir con keys). Al exportar especificar `--clip "nombre"` si existe más de uno. `--duration match` defecto exige tolerancia de un frame; `--duration trim` corta ambas pistas al menor; `--duration extend` mantiene el último cuerpo y vuelve a neutral facial fuera de su duración. No se reemplaza el archivo original ni se modifican sus actions. Solo se selecciona el clip indicado para el GLB final.
- Salida en directorio **no existente**: `curves.npz`, `report.json`, `performance.glb` y, cuando existen, voz fuente, PCM fuente, cues fuente, audio y cues alineados al clip final, rig y mapping. `--format canonical` funciona sin rig/Blender. `--format fbx` produce primero GLB verificado; FBX solo permanece si pasa roundtrip. Si falla se conserva GLB/NPZ, con motivo. La salida indica alias de nombre que Blender genera al reimportar una malla skin; se conserva el nombre en datos GLB, no se confunde un nodo vacío con la malla.
- Los objetos/acciones que un formato no puede representar no se prometen como conservados. Exportación falla ante error de pesos, geometría, duración, material facial o matriz corporal mayor que tolerancia. Las fuentes y acciones restantes siguen intactas en su asset original. No se exporta audio incrustado en GLB.

### Ampliación nativa verificada (opcional)
Si tiene una revisión **nativa neutral, reposo, sin LOD** de Character y la instalación oficial MPFB2 2.0.18 fijada por el lock Character:
```bat
ABRIR_FACIAL.bat prepare-native "C:\proyecto-character\revisions\1" "%LOCALAPPDATA%\character-core\blender_profile\extensions\user_default\mpfb" "C:\facial\rig_nativo"
ABRIR_FACIAL.bat map-target "C:\facial\actuacion" "C:\facial\rig_nativo\facial_native.glb"
```
Indicar ruta real a MPFB. Valida árbol hash EXACTO, base OBJ, todas las caras/índices de Basis, escala, mezcla nativa y máscara/región de cabeza. Lee deltas reales de unidades de expresión CC0, no escala regiones a ojo. Entrega copia editable `facial_native.blend` con controles de modelado originales y 15 morphs verdaderos nuevos; más GLB de copia neutral horneada tras quitar auxiliares, con rig/mallas/materiales. No altera instalación ni fuente Character, no aplica índices a un GLB/LOD. Los ojos separados y cejas laterales son independientes; sonrisa/ceño y browInnerUp son combinados, mandíbula y pucker auténticos. No se dispone de pack de targets fonéticos verificado dentro del MPFB fijado; vocales distintas se reservan a rigs que realmente las tengan. Valida todos los 15 deltas después de reimportar; el informe contiene hashes de los targets, mezcla y mediciones. Ropa/piel bajo máscara se conserva en la copia GLB para personalización; no se hace fitting facial nuevo sobre accesorios y no se certifica ropa facial/máscaras complejas. No distribución de MPFB ni de los modelos.

## API y cancelación
`from mocap_core.facial import Project, Job, Track`; `from mocap_core.facial import api, media, detector, native`. Crear `p=Project.create(path)` o abrir `p=Project(path)`; state,revision por `p.state(),p.revision`; `p.move(-1/1)` undo/redo. Las funciones API están documentadas por sus firmas:
```python
job = Job(progress=lambda stage, done, total: print(stage, done, total),
          monitor=lambda bgr, status: print(status.get("flags")))
api.import_video(p, path, timestamps=None, job=job)
api.track(p, model_dir, job=job, profile="low_cpu", neutral_s=2,
          source_mirrored=False, store_landmarks=False)
api.import_audio(p, wav, job=job)
api.import_cues(p, cues_json, job=job)
api.align(p, job=job, fps="30000/1001", mouth_mode="cues", audio_offset_s=.12)
api.map_target(p, glb, accept=True, job=job)
api.evaluate(p, job=job)
api.export(p, new_dir, format="glb", clip=None, duration="match", job=job)
# Otro hilo puede llamar job.cancel(); cada trabajo tiene su propio Job.
```
`media.capture`, `detector.install_model`, `api.diagnose`, `api.inspect_target`, `native.prepare_native`. No ejecutar trabajos largos en el hilo de UI (F2). El callback monitor es síncrono, debe retornar rápido y conservar a lo sumo la última imagen. `Job` expone progreso y Event de cancelación. Cualquier excepción recuperable reporta CLI exit 1; Ctrl+C exit 130. Revisión anterior sigue publicada, a lo sumo quedan assets content-addressed huérfanos reutilizables, no revisiones parciales. Consulte logs locales; no se envían.
