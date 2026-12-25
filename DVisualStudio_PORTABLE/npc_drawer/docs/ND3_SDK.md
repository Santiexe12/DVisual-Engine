# ND3 · SDK neutral y adaptador Godot 4

## Intercambio abierto

Comando:
```sh
PYTHONPATH=src python -m npc_drawer export-bundle proyecto.dvworld carpeta_nueva
PYTHONPATH=src python -m npc_drawer export-bundle proyecto.dvworld carpeta_subset --select UUID --previous carpeta_nueva
```

`--production --accept-warnings` es explícito; producción rechaza errores.
Se conserva la exportación ND1/ND2 export-neutral-map. El bundle ND3 usa
map.json como fuente de verdad y manifest.json con identidad, revisión,
modo, hashes y archivos. Incluye map_transform, surfaces, profiles, routes,
zones, agents, population_groups, schedules, interactions, portals, events,
nav_grids, templates, diagnostics, validation, changes, schema, README y
waypoints.csv, y arrays necesarios. Los assets raster, escenas y texturas
originales no se incluyen. La selección sigue referencias por UUID en
las definiciones y conserva contexto espacial completo: no recorta las
mallas de otras superficies, para no destruir conexiones.
El comparador calcula altas/bajas/cambios de rutas por SHA256 canónico;
no mezcla directamente con un juego. read_bundle comprueba los hashes,
colecciones y esquema espacial ND1/ND2. No confundir modo producción
con certificación de física del juego.

XYZ derecho, Y arriba, XZ horizontal, unidades métricas cuando calibrado.
Godot 3D usa XYZ directamente; 2D usa (X,Z) * pixels_per_meter.
En Unity o Unreal desarrollar un adaptador explícito de ejes, orientación,
unidades y locomoción para el proyecto concreto. Unreal suele emplear
cm y Z arriba: la conversión debe incluir unidades y handedness; no se
entrega plugin C#/Blueprint/C++ verificado. CSV contiene lista básica;
JSON conserva orden y semántica. No instalar ni copiar automáticamente
archivos a proyecto real.

## Godot

Copia manualmente godot/addons/dvisual_npc/ en el proyecto de confianza.
map_export.gd es el exportador de escenas de ND1 reutilizado
(dv_map_export.gd original). Llama explícitamente a
`export_map(root, ruta_nueva, 3)` o dimensiones 2 y pixels_per_meter.
Recoge transforms globales, mallas, colisión compatible, nav regions,
links y metadata. CSG, heightfield, shapes no compatibles o geometría
procedural requieren conversión/acción explícita.

`loader.gd` (RefCounted): load_bundle(carpeta, allow_draft=false) verifica
manifest, hashes, versión, unidades, referencias, nodos, horarios, portales.
`controller.gd` (Node): configure(loader, agent_id, body, NavigationAgent,
pixels_per_meter=1, debug_only=false, seed_value=0). Conecta señales
move_3d/move_2d al controlador de locomoción del juego. No asigna posición
a CharacterBody ni añade autoload. En avoidance conecta velocity_computed
del NavigationAgent al controlador, como indica Godot. El controlador
espera NavigationServer sincronizado, consulta get_next_path_position
en physics tick y detiene movimiento si no hay camino. Si no hay navmesh,
debug_only explícito permite previsualización directa, no navegación física.
El motor del juego tiene autoridad sobre colisiones, animación y reservas.

Señales arrived, action_requested, schedule_changed, blocked,
portal_requested, event_received, task_requested, interaction_requested.
set_game_seconds selecciona agenda; set_context recibe condiciones explícitas.
set_portal controla disponibilidad; confirm_portal solo después de que el
juego haya realizado la transición real (no teletransporte automático).
emit_event aplica condición y deduplica instancia; las interrupciones
narrativas, reservas y acciones de zona/interacción en runtime se conectan
al juego con señales, no se impone IA global. El simulador ND2 sí ejecuta
su propio modelo de eventos y reservas para preview. Rutas ponderadas y
ramificadas se evalúan con seed; la física específica de vehículos/barcos
queda en el adaptador de locomoción.

## Reproducción de la prueba de integración

Copiar a un directorio de prueba nuevo (no a un juego) los siguientes:
- godot/example/project.godot y godot/example/test_runtime.gd.
- godot/addons/dvisual_npc/ dentro de addons/.
- fixtures/nd3/godot_bundle/ como bundle/.
- fixtures/nd3/godot_fixture_ids.json como fixture_ids.json.

Ejecutar `godot4 --headless --path DIRECTORIO_PRUEBA --script test_runtime.gd`.
El script crea regiones navegables 2D y 3D con datos explícitos y dos
CharacterBody placeholder; señales conectadas al controlador de juego,
path real de NavigationServer, llegada, espera, horario y puerta
bloqueada/reabierta. También exporta la escena de confianza a un
archivo temporal user:// y verifica sus datos. El conjunto de prueba no
instala addons en proyectos desconocidos. Se probó Godot 4.8 Linux;
otras versiones 4.x requieren validación.
