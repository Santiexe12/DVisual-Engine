# ND2 — Guía de uso del motor local

ND2 amplía el motor espacial ND1. No hay interfaz gráfica ND2: la edición
interactiva y el launcher de NPC Drawer son trabajo reservado a ND3.
Se mantienen Python >=3.11, NumPy y Pillow, sin nuevas dependencias de ejecución,
servicios remotos ni instalaciones automáticas. Ver README para configurar Python.

## Ejemplo incluido

Desde `npc_drawer/`, Windows CMD (elige una carpeta nueva para el proyecto):

```bat
ABRIR_NPC_DRAWER.bat unpack fixtures\nd2\warehouse.dvworld.zip "%USERPROFILE%\warehouse.dvworld"
ABRIR_NPC_DRAWER.bat diagnostics --project "%USERPROFILE%\warehouse.dvworld"
ABRIR_NPC_DRAWER.bat route list "%USERPROFILE%\warehouse.dvworld"
ABRIR_NPC_DRAWER.bat route validate "%USERPROFILE%\warehouse.dvworld" --profile 49b6c099-1de4-47dd-b606-c8013f59a05d --context fixtures\nd2\context.json
ABRIR_NPC_DRAWER.bat simulate "%USERPROFILE%\warehouse.dvworld" --seed 7 --duration 10 --context fixtures\nd2\context.json
ABRIR_NPC_DRAWER.bat population generate "%USERPROFILE%\warehouse.dvworld" --dry-run
```

En Linux: `export PYTHONPATH="$PWD/src"` y sustituye el BAT por
`python -m npc_drawer`, las rutas por rutas POSIX y la carpeta por, por ejemplo,
`/tmp/warehouse.dvworld`. El proyecto tiene superficies reales de un fixture
sintético: dos niveles, un puente, una isla y corredores; usa el archivo
`ids.json` para consultar las referencias explícitas. El informe y timeline
incluidos son resultados ejecutados, no una simulación animada ficticia.

## Operaciones ND2

- `behavior export PROYECTO SALIDA.json` exporta las definiciones versionadas;
  `behavior apply PROYECTO BUNDLE.json` añade entidades. `--upsert` autoriza
  actualizaciones por UUID; sin él, un conflicto aborta.
- `route list PROYECTO --query TEXTO --tag TAG --sort usage`: filtra e indexa.
- `route export PROYECTO SALIDA.json` o CSV; `route import PROYECTO ARCHIVO`.
  JSON conserva ramas y metadatos; CSV es el formato básico de lista;
  `--preserve-ids` es explícito.
- `route edit PROYECTO COMANDOS.json`: una lista de objetos
  `{"op":"reverse","args":{"id":"UUID"}}`, por ejemplo. Admite undo, redo,
  metadata, insert, remove_nodes, reorder, reverse, duplicate, patch_nodes,
  transform, split, merge, delete, resample, add, snap, simplify, smooth,
  freehand. Las operaciones de superficie necesitan perfil, consultar
  las firmas en behavior/routes.py. Las transacciones se validan antes de
  persistir. El historial undo/redo se mantiene en una sesión del editor
  o lista de comandos; el guardado persistente conserva revisiones ND1.
- `navigate PROYECTO --start X Y Z --end X Y Z --start-surface UUID
  --end-surface UUID --profile UUID`. Devuelve estado, longitud, coste,
  waypoints y diagnóstico; `--no-partial` deshabilita rutas parciales.
- `population generate PROYECTO --group-id UUID --seed 7 --dry-run`.
  Sin dry-run guarda el resultado mediante Project.save.
- `simulate PROYECTO --seed 7 --duration 10 --dt 0.1 --queries-per-tick 16`
  permite `--start-time`, `--clock-rate`, `--context`, `--events`, `--interest X Z RADIUS`
  y `--output ARCHIVO_NUEVO.json`. El JSON de eventos es una lista de objetos
  con tick y cambios explícitos de context, portal/enabled, zone/enabled o
  event_id/instance_id/payload. No es código ejecutable.
- `export-neutral-map PROYECTO DIRECTORIO_NUEVO` conserva las definiciones
  ND2 como datos. No constituye integración de física final en un motor.

Las operaciones destructivas requieren un destino nuevo o una actualización
explícita al proyecto, con revisión y recuperación ND1. No operar sobre un
proyecto de juego real. Cada comando tiene ayuda `--help`.

## API y límites

Consultar ND2_CONTRATOS.md, los JSON Schema en schemas/ y los ejemplos en
fixtures/nd2/. ND2_ACEPTACION.md contiene la matriz y los tiempos realmente
medidos. El motor final de juego conserva la autoridad de colisiones.
