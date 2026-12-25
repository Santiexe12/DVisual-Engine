# ND2 — Contratos de integración

## Mapa de equivalencias

- core/models.py: MapDocument y validación ND2 aditiva; core/storage.py:
  revisiones ND1, persistencia y reimportación con huérfanos explícitos.
- behavior/models.py: entidades ND2 versionadas, UUID y referencias;
  behavior/commands.py: transacciones, historial acotado, apply/revert.
- behavior/routes.py: RouteEditor, búsqueda, índice inverso, interpolación,
  edición, resolución del próximo nodo y métricas geométricas/navegadas.
- behavior/geometry.py y population.py: geometrías, máscaras de zonas y
  generación determinista por perfil, cupos y semilla.
- behavior/conditions.py, schedules.py, events.py: DSL declarativa,
  intervalos y precedencias, interrupción y reanudación.
- behavior/reservations.py: capacidad, cola, TTL, cooldown y cancelación.
- navigation/types.py, grid.py, navmesh.py, planner.py:
  PathRequest/PathResult, proveedores independientes y coordinador.
- behavior/simulation.py: estado de agente y Simulation, tick, reloj,
  _intent, reservas, movimiento, avoidance, presupuesto, timeline y snapshot.
- behavior/cli.py: CLI ND2, no modifica otros estudios ni abre interfaces.
- exporters/neutral.py: intercambio aditivo versionado; no adaptador final ND3.

## Coordenadas y navegación

Conservar XYZ mundo, Y arriba y referencia explícita a superficie/piso.
La escala procede de ND1. Mapas sin calibrar no certifican navegación métrica.
El grid usa celdas explícitas por superficie; desconocido no es libre.
Comprobar paso, pendiente, altura (si conocida), área y disco barrido con radio,
sin diagonales que corten una esquina. Una malla visual no es una navmesh:
solo triángulos explícitamente autorizados. El proveedor de malla genera
adyacencias por borde compartido 3D, busca en portales muestreados con coste
no negativo, y aplica funnel en corredor planar si el resultado se valida.
La discretización conservadora puede rechazar pasos físicamente posibles.
La conectividad vertical necesita portal explícito; cerrar un portal cambia
revisión e impide usar plan obsoleto. El snap no cambia superficie.
Los techos desconocidos se diagnostican: no se inventa clearance vertical.
El motor de juego deberá validar colisiones, giros físicos y evitación final.

## Definiciones y flujo

Los registros versionados se preservan por UUID. Ediciones se realizan sobre
las definiciones, no sobre los waypoints derivados; las curvas se verifican
contra el corredor antes de aceptarse, y las acciones de nodos se protegen
al simplificar. Se pueden compartir rutas y variantes sin copiar identidades
de instancia. El orden, referencias, tags y revisiones son explícitos.
La búsqueda inversa y la validación de rutas se exponen como API y CLI.

RouteEditor expone creación/edición masiva, split/merge con protección de
referencias, undo/redo y operaciones geométricas. La edición de bucles usa
metadata sobre el tipo. La lógica de recorrido en next_node utiliza dirección,
cierre de bucle y ramas/condiciones; Simulation resuelve objetivos mediante
el proveedor, no por interpolación ciega de una recta. Tipos distintos permiten
intenciones de trayecto lineal, regreso, circuito, patrulla, ramas,
origen-destino, deambulación/corredor y modos específicos. El modo de
transporte se gobierna por las superficies, etiquetas y perfil explícitos,
no por una física especializada de ruedas, barcos o vuelo. Vuelo volumétrico
3D no se implementa en ND2. Las señales de acción son datos para integración,
no se ejecutan scripts ni animaciones externas.

Zonas: polygon con agujeros, multipolygon, corridor, point y máscara raster
dispersa; muestreo acotado, cupo y compatibilidad antes de asignar.
AgentDefinition conserva identidad, perfil, agenda, zonas y rutas;
PopulationGroup genera UUID estables por grupo y semilla y reporta déficit.
No modifica otros grupos al regenerar uno. Los templates son versionados,
independientes de assets de juego.

Agenda: segundos de juego y tick de movimiento independientes, intervalos
semiabiertos, medianoche y prioridad/fallback. La DSL valida claves y tipos,
UNKNOWN se trata conservadoramente. Eventos explícitos suspenden/reanudan
intenciones; no hay detección automática de un videojuego externo.
InteractionPoint reserva slots, cola por orden, TTL y cooldown. La disponibilidad
dinámica tiene revisión y se invalida si cambia su condición.

Simulation.step() ejecuta un tick determinado por dt (default 0.1 s);
advance acumula tiempo con máximo catch-up. Reloj y tiempo son modificables;
skip_time conserva posición. snapshot/restore conserva estado ejecutable de la
sesión compatible, no es un savegame del motor final. El reporte diferencia
agentes configurados/activos/virtualizados y registra fallos, rutas parciales y
movimiento real. La evitación usa spatial hash con vecinos acotados, no ORCA
ni garantía de colisión física exacta. El modo lejano es abstracto y visible;
agentes inactivos no solicitan rutas. El benchmark explícitamente no usa LOD.
Límites de cola, caché, geometría, historial y timeline evitan crecimiento
sin control; cancelación por Job de ND1. 

dvworld y dvnav mantienen versión de esquema espacial y añaden behavior_version
1; documentos ND1 siguen válidos. dvbehavior, dvroute y dvpopulation-template
son esquema 1. El generador y ejemplos están en schemas y fixtures. Reusar
Project/Job ND1, no crear otro sistema de persistencia o workers.
