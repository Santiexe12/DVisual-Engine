# D'Visual Animation — Alpha 0.4 / motor A
Base: suite Alpha 0.2 + parche 0.2.1, Motion 0.5.0. Motor local, sin venv nuevo ni dependencias añadidas. No es el editor visual de B. No reemplaza las operaciones de captura, seguimiento, reconstrucción ni el launcher.

## Instalación y uso

Cerrar D'Visual Studio. Descomprimir el overlay sobre la carpeta que **contiene** DVisual_Studio, conservando rutas. No copiar Character del encargo anterior. No modificar código a mano. Revisar MANIFEST_ANIMATION_A.json en la raíz del overlay antes de ensamblar si otra rama también cambió Motion. El ensamblador regenerará el manifiesto global después de fusionar Alpha 0.3.

Desde `DVisual_Studio/multicam_mocap_core`, usar el Python del entorno Motion (3.11/3.12 x64) ya instalado. Si no está instalado en modo editable, en CMD:

```bat
set PYTHONPATH=src
python -m mocap_core.animation --help
```

Para evitar diferencias entre shells, se recomienda `--json @argumentos.json` en Windows. Ejemplo de contenido para create:

```json
{"project_id":"proyecto"}
```

Comando: `python -m mocap_core.animation proyecto_anim create --json @argumentos.json`.
Cada comando recibe un objeto JSON de argumentos keyword; el archivo indicado es explícitamente aprobado por el usuario. Todas las respuestas son JSON `{"ok":true,"result":...}` o `{"ok":false,"error":{"code":...,"message":...,"stage":"animation","recoverable":...}}`. Código 4 cancelado, 1 error, 0 correcto; `--progress` escribe eventos JSON en stderr. Ctrl+C cancela evaluaciones/importación rigged/export (procesos Blender también). Los cambios breves de proyecto son transacciones atómicas.

## API Python para B

```python
from mocap_core.animation import create_animation_project, AnimationProject

p = create_animation_project("D:/Proyectos/Anim", "anim")
p.import_take("capture_01", "D:/Motion/exports/take.motion.npz")
# O bien p.import_take("capture_01", core=core, session_ref=session_id,
#                      corrected=False)  # get_skeleton vigente, no cambia la sesión.
p.create_clip("walk", "capture_01", fps=30, tags=["cuerpo"], category="locomotion")
p.inspect_target("D:/Character/personaje.glb", contract="D:/Character/rig.json")
proposal = p.propose_mapping()
# si blocked no está vacío, seleccionar overrides con nombres reales
# p.set_mapping({"left_arm": "upper_arm.L"}, fingerprint=p.snapshot()["target"]["fingerprint"])
p.add_operation("walk", {"id":"smooth1","kind":"smooth","strength":0.35,
                         "joints":["left_arm","right_arm"],"preserve_rad_s":6})
p.add_operation("walk", {"id":"feet1","kind":"feet","blend_s":0.08,
                         "min_contact_s":0.14})
pose, report = p.evaluate("walk", progress=lambda step,value: print(step,value))
# El cliente usa pose["times_s"], pose["positions_m"], pose["rig_heads_world_m"]
# y el rig real; export consume exactamente la misma evaluación.
p.export("walk", "D:/Anim/export", "glb")
p.undo()
p.redo()
p = AnimationProject("D:/Proyectos/Anim")
```

La lectura/escritura del proyecto es síncrona y ligera; evaluación, inspección, importación, export y copia de archivos grandes deben ir en job de fondo en B. Progreso es callback `(stage, fraction)`, cancelación `cancelled: callable -> bool` (p.ej. Event.is_set). Nada escribe en skeleton.npz/world.npz ni vuelve a rastrear vídeo. No hay un nuevo proceso Blender por frame de preview. El cliente B debe impedir dos ediciones simultáneas; mutaciones usan bloqueo OS de Motion. Un export detecta un cambio de fingerprint antes de publicar.

### Comandos/argumentos CLI y métodos

Cada fila corresponde a un método real. Pasar los campos indicados en JSON.

| Comando | Campos principales |
|---|---|
| create, snapshot | project_id (create); snapshot sin parámetros |
| import_take | take_id, source (NPZ), origin opcional, cuts_s opcional (segundos relativos); get_skeleton mediante API Python |
| import_rigged_animation | take_id, path (FBX/GLB), profile dict, contract path, action, armature, blender opcionales |
| inspect_target | path (GLB/FBX/BLEND), contract (rig.json), profile dict, armature, blender opcionales |
| propose_mapping; set_mapping | sin args; overrides dict canonical->bone/null, fingerprint opcional |
| create_clip | clip_id, take_id, name, fps, root_mode, tags, category |
| edit_clip | clip_id + name/tags/category/fps/loop/loop_blend_s/root_mode/initial_root_m |
| transform | clip_id, kind=trim (start_s,end_s), speed (factor), reverse, repeat (count) |
| split | clip_id, at_s, left_id, right_id (conserva original) |
| join | first, second, new_id, fade_s (conserva originales) |
| duplicate | clip_id, new_id |
| set_prop | clip_id, object_id, keys, mesh opcional (OBJ/FBX/GLB), scale |
| replace_prop_mesh | clip_id, object_id, mesh |
| add_operation | clip_id, operation (ver abajo) |
| add_contact | clip_id, contact (kind se fija a contact) |
| reset_operation | clip_id, operation_id (reset no destructivo de ese ajuste) |
| add_marker | clip_id, name, time_s |
| undo, redo | sin argumentos |
| library_list | query, tag, category opcionales |
| evaluate | clip_id, use_target, cache; CLI output (NPZ explícito) |
| export | clip_id, output_dir, fmt=canonical/fbx/glb, blender opcional |

`python -m mocap_core.animation proyecto_anim import_take --json @importar.json` y análogos. Ejemplo de importar.json: `{"take_id":"captura","source":"D:/Motion/exports/take.motion.npz"}`. Ejemplos de argumentos para cada operación se encuentran en este documento.

## Contrato

- animation.json version 1.0: project_id, revision monotónica, cursor, history (hasta 128 revisiones); cada snapshot incluye takes, target y clips. JSON Schema y validación semántica. IDs alfanuméricos/guion/underscore, no reservados Windows. Assets copiados por SHA256 bajo assets/, fuentes requeridas se validan al evaluar. El proyecto puede moverse completo. No incluye vídeo. No ejecuta scripts de .blend; worker existente usa --disable-autoexec. No abrir archivos desconocidos sin confianza: Blender sigue siendo parser de archivos externos.
- Pose canónica de Motion: joint_names, parents, rest_offsets_m, root_position_m, local_quat_xyzw, global_quat_xyzw, positions_m, joint_state; +X izquierda del actor, +Y arriba, +Z frente, diestro, metros. Los tiempos originales nanosegundos se preservan como origin_ns y tiempos relativos crecientes. Importa motion.npz canónico de Motion; si fue exportado in_place, la traslación horizontal previamente descartada no se puede recuperar. La raíz de evaluación se alinea al primer cuadro y se suma initial_root_m en metros destino; in_place quita solo X/Z, mantiene desplazamiento vertical.
- Pose de salida: times_s de clip, manual_mask booleano, source_local_quat_xyzw/source_root_position_m para comparar preedición, arrays canónicos y, si hay rig, rig_bones, rig_basis_quat_wxyz (WXYZ, worker Blender), rig_root_location, rig_heads_world_m, rig_rotations_world. Reporte contiene rig_mapping, rig_axes_canonical_to_blender y rig_origin_world_m (posición de hips en reposo). Para convertir punto canónico relativo a origen destino en Blender: `world = axes @ point + rig_origin_world_m`. Los ejes de Character no se copian como si fueran los de Motion.
- Retarget: propuesta por semantic+nombre+padre+cabeza contrastados con archivo real; luego perfil explícito, alias normalizado y lateralidad; override reproducible con fingerprint. resolve/check/Target/adapt/apply manejan reposos A/T y escala, rotación de mano, longitudes y matriz destino. Bloquea ambigüedad y torso/brazos/piernas esenciales ausentes; dedos ausentes generan advertencia. Ningún hueso se asigna dos veces. No se admiten escala negativa, no uniforme, cizalla, escena no métrica, jerarquía cíclica. El perfil de Mixamo estándar se reutiliza; se permiten perfiles externos explícitos. Los candidatos ambiguos no se adjudican por inferencia anatómica automática.
- Import rigged: una acción activa o nombre explícito, FBX/GLB; muestrea Blender a FPS de escena, invierte alineación de reposo al canónico, verifica cabezas reconstruidas (5 mm). Rechaza NLA activo, escala/transformación de objeto animada, constraints vivos y traslaciones no representables; no trae morphs ni animación facial. Fuente no observada se etiqueta ESTIMATED.
- Timeline usa Sampler/SLERP y frame_times de Motion: incluye final sin loop y omite último equivalente si loop; redondeo a la rejilla FPS existente. Operaciones de velocidad positiva, inversión (no espejo), recorte, repetición y crossfade mantienen árbol de fuente. Composición alinea la traslación de raíz, no fuerza giro corporal; los rigs incompatibles no se mezclan. Ventanas, props, marcadores y keys se retemporalizan; crossfade corta las restricciones de ambas partes en el punto medio para evitar superposición. Los props se desplazan según la traslación relativa en el rig vigente al editar; revisar sus anclas si se cambia de rig después. B no debe asumir que una unión mantiene automáticamente el agarre de dos props diferentes.
- Evaluación única: timeline final/FPS -> keyframes y suavizado SO(3) (cortes, huecos, estados DEFAULT/HELD, umbral de velocidad) -> adapt/escala de rig -> pie/guitarra -> contactos explícitos finales -> pack/FK -> apply y export. Orden de las operaciones dentro de cada fase importa. Las máscaras manuales no reemplazan bits de OBSERVED/ESTIMATED/CONTACT; interpolación nueva añade INTERPOLATED. Cache content-addressed por fuente, rig, mapeo y clip; si está corrupta, recalcula; fuente alterada bloquea. No se recalcula automáticamente guitarra sobre fuente con CONTACT; importar toma sin corrección si se quiere refit.
- Los clips son indexables por nombre, tags, duración, FPS, categoría, rig y calidad evaluada (caché local); refleja dependencia faltante. El duplicado comparte fuentes. Rendimiento medido en informe. No se guardan miniaturas en A (opcionales).
- Export mantiene la armature, malla skinned y materiales que el backend soporta. FBX/GLB se reimportan por worker y se comparan con la pose evaluada, no con una aproximación distinta. Los props se entregan explícitamente **como track separado** `prop_<id>_matrix` en motion.npz; no insertados en FBX/GLB. Reporte marca Godot como no probado. Salida estable clip_id.motion.npz, clip_id.report.json y clip_id.fbx/glb. Solo reemplaza archivos de exportación previa que coincidan con el hash del informe; evitar nombres externos coincidentes. Reporte se publica al final. No se alteran fuentes.

## Operaciones de edición (JSON)

```json
{"id":"s1","kind":"smooth","strength":0.45,"start_s":0.0,"end_s":1.2,"joints":["left_arm","left_forearm"],"preserve_rad_s":6}
```
```json
{"id":"pose1","kind":"keyframes","joint":"left_arm","start_s":0.0,"end_s":1.0,"keys":[{"time_s":0.0,"quat_xyzw":[0,0,0,1]},{"time_s":1.0,"quat_xyzw":[0,0,0.70710678,0.70710678]}]}
```
Canal root: `"channel":"root","axes":[true,false,true]` y keys con position_m. Rotaciones se guardan en cuaterniones unitarios XYZW. B convierte grados a radianes antes de generar cuaternión. No hay keys de traslación individual de huesos no raíz (romperían longitudes). Reset selectivo por id de operación.

```json
{"id":"feet","kind":"feet","ground_y_m":-1.02,"ankle_clearance_m":0.09,"height_m":0.055,"speed_m_s":0.2,"min_contact_s":0.14,"blend_s":0.08,"pelvis_max_m":0.035}
```
Si no se indica ground_y_m, estima altura baja del tobillo (clearance=0). Umbral de altura/velocidad, evidencia de observación, duración, histéresis, altura pelvis y cortes. Ancla mediana de apoyo; dos huesos conservan plano de rodilla, blend dentro de apoyo, pelvis acotada. No es detección física de la suela ni colisión con el piso. En un plano medido, establecer clearance real.

Objeto: `set_prop("walk","guitar",[{"time_s":0,"position_m":[.42,.36,.3],"quat_xyzw":[0,0,0,1]}],mesh="guitar.glb",scale=1)`. La pose del marcador no depende del modelo visual; escala de ancla de contacto por defecto deriva de scale (geometría guitarrística en metros ya medidos, no se escala automáticamente). Sustituir mesh no altera puntos ni claves.

```json
{"id":"grip","kind":"contact","object_id":"guitar","effector":"left_hand","anchor_m":[0.05,0,0],"anchor_quat_xyzw":[0,0,0,1],"start_s":0.2,"end_s":1.0,"weight":1.0,"blend_s":0.1,"priority":10,"max_move_m":0.35}
```
Prioridad mayor gana en mismo efector; mano/pie se resuelven con IK dos segmentos y orientación opcional. Residuo informado, incluso fuera de alcance. No colisión general. Las anclas manuales prevalecen sobre el pie automático.

Guitarra: operation kind guitar, profile = objeto de configs/instrument_example.json (medir instrumento para uso real), object_id, events con chord_hold (start_s,end_s,chord,use_reference=true), pluck (time_s,hand,finger,string) o strum (time_s,direction,strings,finger opcional); reutiliza solve_contacts: dedos reales, cuerda y traste, geometría de cejuela/puente, digitaciones simultáneas de C/G/Am/Em/Dm/F. D no está en la secuencia por defecto. F aproxima cejilla con punta/nudillo y mide ambos, no presión física de cada cuerda. Las dimensiones de ejemplo no son mediciones. Las cuerdas al aire no generan ancla de presión. No se detecta acorde desde audio. `settings` permite ajustar blend_s, max_correction_m, hand_rotation_max_deg y tolerancia. La pose del objeto se interpola por claves; resultado manual/sintético marcado en manual_mask. Los ataques de la mano derecha requieren los dedos correspondientes. Si falta hueso, omite y avisa.

## Límites deliberados de A

No se entrega GUI, reproducción 3D ni integración Alpha 0.3 (Tanda B). No hay cámara, detección facial, mocap de guitarra real, colisión física de props, deformación facial, importación de restricciones o retarget universal. La interpolación cruza huecos de fuente como estimación, pero el suavizado/autoapoyo se segmenta para no extenderse a través del corte. La estimación por alias requiere revisión en rigs desconocidos. Las animaciones con deformaciones no representables se rechazan en importación. Godot y Windows no se han probado aquí. Ver TEST_REPORT_ANIMATION_A.md.
