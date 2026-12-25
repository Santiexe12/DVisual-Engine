# Alpha 0.3 · Character en vivo (U1)

## Uso diario (Windows 10/11 x64)

1. Extrae el ZIP completo **en una carpeta nueva**. Conserva la Alpha 0.2 y tus carpetas de proyectos como respaldo. No copies personajes ni cachés al directorio de la suite. Los proyectos siguen utilizando el esquema 1.2 original.
2. Abre `ABRIR_DVISUAL_STUDIO.bat` → Character. Se reutilizan el venv y el perfil MPFB2 2.0.18 existentes. No se necesita otro motor ni conexión permanente.
3. Abre una carpeta con `project.json` o crea un proyecto y pulsa **Generar personaje**. El primer fotograma aparece solo. Si faltan Blender o MPFB2, usa Diagnóstico/Configurar MPFB, como en 0.2.
4. Arrastra cualquier control de Forma; cambia de grupo para cabeza, rostro y apariencia. Los números se confirman al escribir un valor válido (320 ms o Enter/salir del campo). Altura: 1.2–2.2 m; déjala vacía para volver a la altura relativa. El motor advierte si no alcanza la medida.
5. Arrastre izquierdo: órbita. Rueda: zoom. Arrastre central/derecho: desplazamiento. **Cuerpo/Rostro** reencuadran en 3D; no renderizan PNG. El botón PNG abre una vista de calidad aparte. Cámara conservada entre cambios de la misma sesión.
6. Rig, pose y expresión se aplican al elegir la opción. Vestir/quitar e importar siguen siendo acciones intencionales. Selecciona la pieza y el material; **Asignar material** confirma una asignación nueva. Cambia color, brillo y relieve del material ya asignado: se guardan al estabilizar la edición. El núcleo rechaza controles que no admite ese material.
7. «Actualizando…»/«Ajustando ropa…» significa cálculo; el visor conserva el último fotograma. «Guardando…» indica trabajo de confirmación; puedes seguir editando la forma. «Guardado» confirma la revisión en disco. Si falla, Reintentar o Revertir borrador. Si otro proceso modificó el mismo parámetro, compara y elige qué conservar; no hay sobreescritura silenciosa.
8. Exportar, abrir otro proyecto y cerrar pasan por una barrera de confirmación. Si un ajuste no se guardó, la acción no continúa. El informe de exportación registra la revisión que se utilizó.

En caso de que OpenGL no pueda iniciarse, se activa **Modo de compatibilidad** (PNG automático después del guardado; no es la edición 3D). Conserva el modelo confirmado y muestra el error; prueba Reintentar tras solucionar el driver. El PNG se limita a la vista de calidad, no es el motor de la ruta interactiva. Si el build de Cycles no dispone de OpenImageDenoise, se renderiza sin ese denoiser.

## Perfil ligero y configuración

- Python/Tk, NumPy y jsonschema existentes. Sin dependencias pip nuevas ni wrapper de OpenGL; WGL/GDI/OpenGL del sistema en Windows x64, GLX/libGL/libX11 en Linux X11; se requiere contexto de compatibilidad y VBO. Si Tk dispone de pantalla pero no de contexto OpenGL compatible se emplea la alternativa PNG; sin pantalla se usa la API/CLI. Windows se debe validar en el equipo destino.
- Por defecto 2 threads en el cliente Character, coalescencia 35 ms, settle 550 ms, texturas de vista hasta 512 px; límite de intercambio 192 MiB por archivo y 2 millones de esquinas. El visor usa luz ambiental/direccional, z-buffer, VBO para posición/normal/UV/índices y texturas RGBA. Solo dibuja por demanda; reduce resolución mientras el dibujo es lento si FBO está disponible y vuelve a la resolución completa al parar. No toca las texturas de exportación.
- Configuración opcional: copia `configs/defaults.toml` a tu carpeta de configuración y señala su ruta mediante la variable de entorno `DVISUAL_CHARACTER_CONFIG`. Ajusta `backend.threads`, `live.texture_limit` (64–1024), `live.timeout_s` (5–600), `live.settle_ms` (300–3000), `live.coalesce_ms` (30–80). Si utilizas un TOML propio, define también la carpeta de proyecto y, si quieres el mismo perfil ligero, `threads = 2`. En funcionamiento normal no se requiere terminal.

## Diseño técnico

- `live/session.py`: revisión confirmada, valores confirmados, borrador, altura absoluta, secuencia, un frame en vuelo y un pendiente latest-wins, un commit. Rebase de cambios posteriores al envío. Validación `merge/recipe`, sin escrituras por gesto.
- `CharacterCore._prepare_build`: preparación común con las transacciones. `prepare_live` deriva una receta efectiva completa a partir de revisión base y cambios; `commit_live` crea una única revisión con los controles/altura usando `_change/_submit/_build` y `expected_revision`. La vista no escribe `project.json`. `live_snapshot` verifica hashes de la revisión. 
- `workers/live_entry.py`: una instancia residente, llamadas bpy en el hilo principal. En cuerpo sin pose/prenda/regiones/asignaciones especiales y sin altura absoluta, retiene base de MPFB, pesos de shape keys reales y macros por `HumanObjectProperties.set_value` + `TargetService.reapply_macro_details` (contrato comprobado en 2.0.18). No acumula deltas; se retiran macros de peso cero al crecer la caché. En reposo el visor no necesita recalcular el rig para mostrar la superficie; la revisión sí reconstruye rig y pesos autoritativos. La altura absoluta y los estados con ropa, pose, expresión y cambios de topología pasan por la creación/ajuste auténticos del núcleo con el runtime aún residente. Los cambios de pieza/pose/rig/material se muestran desde su nueva instantánea confirmada. La geometría se extrae del depsgraph, en metros, +Z arriba y frente -Y; normales por esquina, UV por material, transformación normal inversa, triángulos agrupados. Las coordenadas de evaluación se liberan con `to_mesh_clear`. 
- En targets de topología estable el intercambio publica posiciones/normales/atributos dinámicos, sin rehacer índices/UV/texturas. Al variar la escena, compara huella de topología, UV y texturas y sustituye VBO/texturas cuando cambian. Si el frame final coincide con los controles confirmados, conserva el cálculo caliente; en altura resuelta/cambio de operación vuelve a reconciliar con snapshot.
- `live/client.py` / `backend/live_runner.py`: transporte y lectura binaria fuera de Tk, cola acotada, EOF/timeout/cancelación y proceso hijo propio con grupo de procesos. Commit/export se mantienen en la cola pesada existente. Un proceso residente y como máximo un worker pesado de transacción/exportación/PNG.
- `export_character(..., expected_revision=...)` acepta guardia opcional, comprueba revisión antes y después de optimizar y antes de publicar. El informe no atribuye a la revisión anterior un resultado de otra revisión. La API previa mantiene sus argumentos.

### Protocolo local CC LIVE v1

STDIN: JSON por línea, máximo 4 MiB; STDOUT: prefijo fijo `@@CCLIVE@@ ` y JSON por línea; otros logs se drenan y acotan.  
Petición: `{protocol:1,session_id,request_id,base_revision,seq,op,payload}`. Respuesta: mismos identificadores, `status,topology_id,result/error`. IDs aleatorios de 128 bits; secuencia creciente por proceso, UI además descarta token y secuencia propios obsoletos.  
Operaciones: init/snapshot (instantánea propia con ruta restringida a revisión del proyecto y hash verificado por el núcleo), update (receta completa validada), shutdown/EOF. Nunca scripts de modelos ni `shell=True`. Recursos referenciados se restringen a assets del proyecto; targets al MPFB instalado.
 
Intercambio en directorio temporal privado creado por el cliente:
- `frame.npz`: `positions,normals` float32 Nx3; `colors` float32 Mx4, `shine` float32 M, `modes` uint32 M (0 opaco, 1 recorte, 2 mezcla).
- `topology.npz`: `uv` float32 Nx2; `indices` uint32 (triángulos), `groups` uint32 Mx2 inicio/cantidad; `tex0…` uint8 HxWx4 limitadas. La huella SHA-256 identifica buffers estáticos. Solo se escribe si varía. 
- Publicación atómica en nombres fijos, sin rutas de archivo de intercambio provenientes del mensaje. Validación de ZIP/NPY, encabezados, tamaño, dtype/shape, finitud, límites, índices y grupos; `allow_pickle=False`. Un frame en vuelo garantiza lectura antes de sobrescritura. Cerrar/cambiar proyecto retira recursos temporales y termina solo procesos propios.

## Límites del visor

Es una vista de trabajo, no un render PBR final: usa color/tinte, textura de color reducida, UV/repetición, luminosidad y brillo aproximado, recorte y mezcla alfa de materiales reconocidos. No evalúa normal maps/relieve por píxel, AO, subsurface, sombras avanzadas ni grafos arbitrarios; la transparencia combinada se ordena por grupo y no por triángulo. Conserva esos mapas y controles en el material y en la exportación. El PNG opcional usa el material completo del núcleo, sujeto a las capacidades de Blender. Los modelos externos se ven y permiten materiales, no se ofrecen morphs/rig nativos sin compatibilidad. En escenas vestidas el fitting completo puede tardar; la cámara permanece operativa sobre el último frame.
