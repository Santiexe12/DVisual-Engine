# Contratos ND1 — implementación y alcance

## Integración y equivalencias

Base entregada: instalador Alpha 0.10 Asset A1+A2 (no se presupone Folder Optimizer).
`launcher.py`, `desktop_manager.py`, workspace, tema W3, `asset_core` y
`multicam_mocap_core` (incluyendo Animation) permanecen intactos. Sus datos no
son tratados como colliders o navmesh sin exportación explícita. Ningún estudio
depende de NPC Drawer todavía. No se copian activos a proyectos de juegos;
la integración de launcher y GUI corresponde a ND3.

| Contrato | Ubicación funcional |
|---|---|
| Importer/probe/import_map | `src/npc_drawer/importers/registry.py` |
| MapDocument, validate, diagnósticos | `core/models.py`, `core/errors.py` |
| Coordenadas | `core/coordinates.py` |
| Persistencia y reimportación | `core/storage.py`, `core/safeio.py` |
| Superficies, BVH y zonas de selección | `spatial/surfaces.py`, `spatial/index.py`, `spatial/masks.py` |
| Tiles y vista ortográfica | `spatial/preview.py` |
| Worker limitado | `core/worker.py` |
| Adaptador neutral y exportación | `importers/neutral.py`, `exporters/neutral.py`, `godot/dv_map_export.gd` |
| Esquemas y ejemplos | `schemas/`, `fixtures/examples/` |

API Python: `import_map(source, options, progress, cancel, limits=None, job=None, member=None)`
retorna `MapDocument`. El source snapshot temporal vive hasta `doc.close()`;
persistir primero. `Project.save(doc, expected_token, job)` publica revisión
nueva al final; usar token del manifest obtenido al abrir. `MapDocument.data`
es editable; en GUI futura entregar al worker un estado aislado/inmutable,
no mutar compartido durante guardado. `Project.load()` usa arrays mmap y
valida integridad; no pickle. `Worker.start(operation)` acepta una operación,
coalesce progreso y resultado; `poll()`, `cancel()`, `close(timeout)` sin widgets.
No hay pools o procesos residentes por cada entidad. Modelos de circulación,
comandos undo/redo y simulación no implementados: son ND2/ND3.

## Referencias espaciales

Matrices float64 row-major, aplicada a vector columna. Mundo RH, Y arriba, plano
XZ; raster usa [u,0,v]. Origen [x,y,z]. Positivo en plano desde la transformación,
flip_vertical optativo; `MapTransform.normal` aplica inversa transpuesta.
Calibración de un punto fija traslación con escala unitaria (API permite prior);
dos o más ajustan similitud; tres o más no colineales pueden solicitar afín.
Residuales por par. `fixtures/raster-options.json` y este ejemplo:
```json
{"calibration":{"source":[[0,0],[100,0],[0,100]],"world":[[10,20],[35,20],[10,-5]],"flip_vertical":true,"units":"meter","height":0}}
```
La fuente visual nunca se confunde con escala/colisión real. Los estados
son REAL, ESTIMATED, MANUAL, UNAVAILABLE. Los componentes de malla se particionan
por bordes 3D exactamente soldados y clase de pendiente (45° por defecto);
no se sueldan cruces XZ, no se conectan por proximidad ni se certifican techos.
Los bordes de contorno/no-manifold y pendiente quedan registrados. Navmesh
explícita conserva geometría, polígonos/áreas y enlaces; desactivada no es
transitable. La geometría visual conserva `walkability=unknown`. Áreas manuales
expresan intención, no garantía física. No se calculan clearance o conectividad
de navegación aún.

Vista: z-buffer con interpolación baricéntrica de Y por píxel, BVH por
capa y culling de rectángulo/altura. Los rangos cortan por altura interpolada.
Vista base y overlays de malla se componen por grupos (2D primero, 3D encima);
dentro del grupo planar orden/visibilidad/opacidad persistidos; la malla superior
gana en profundidad. No se promete composición de transparencias 3D físicamente
exacta. Caché LRU RAM y disco por firma fuente/opciones/importador, estado de
capas, vista/zoom y tile. Modo de pirámide explícito, pan comparte tiles a igual
nivel; cambios al estado de capa invalidan conservadoramente la firma de vista
(no caché de zonas sucias por edición de pincel). Caché regenerable. Viewport
máximo 4096², sin prefetch de pisos invisibles; decodificadores raster pueden
requerir imagen completa, opción `downsample` explícita. En coordenadas grandes
se usa float64 y el render resta origen en matriz de pantalla. No se suministra
vista 3D auxiliar, minimapa interactivo, herramientas de cursor o cuadrícula GUI;
ND3 deberá consumir matrices y datos, no reconstruir el motor.

## Contrato neutral para Godot/Unity/Unreal y terceros

Entrada `dvmap` v1: JSON UTF-8, `coordinate_system.handedness` right/left,
`up` Y/Z, `units` meter/map_unit, capas con `key` de origen única y estable,
`role` visual/collision/navigation, `vertices` XYZ, `triangles` (índices
base cero) o `polygons` (contornos planos válidos, sin agujeros); opcionales
`level`, `areas`, `metadata`, `tags`, `links`. Cada link tiene start/end XYZ,
enabled/bidirectional y metadata. Transformaciones deben estar aplicadas al
sistema declarado; exportador externo convierte centímetros a metros o usa
`scale` explícita en opciones. No se presume eje por nombre del motor. Las
posiciones globales de escena, colliders y navmesh son exportación explícita
del proyecto confiable. ND1 no ejecuta TSCN, GDScript, Unity o Unreal.

Godot 4: copiar **manualmente** `godot/dv_map_export.gd` al proyecto propio
confiable. Desde código ejecutado deliberadamente por quien posee la escena:
```gdscript
var exporter = preload("res://dv_map_export.gd")
var result = exporter.export_map(get_tree().current_scene, "user://world.dvmap", 3)
# Para 2D calibrado: exporter.export_map(root, "user://world2.dvmap", 2, pixels_per_meter)
```
No sobreescribe salidas. Soporta meshes estáticas accesibles y nodos instanciados
recorridos, Box/Concave 3D, Rectangle/Convex/CollisionPolygon sólido 2D,
NavigationRegion y Links 2D/3D, groups y paths globales. Shapes adicionales,
CSG/MultiMesh/GridMap/TileMap y sprites requieren exportación neutral o raster;
se avisa. No se declara prueba Unity/Unreal: extraer GLB/OBJ o generar dvmap
según esquema y validar con CLI. No cargar sus archivos propietarios.

Salida `dvnav`: directorio nuevo `manifest.json`, `map.json`, `arrays/*.npy`.
JSON de metadatos/IDs/procedencia con transformaciones y binarias little-endian
NPY C-order sin objetos; SHA256 en manifest y refs. Se omiten originales/imágenes
de atlas/raster; mapa visual portable completo es ZIP dvworld. No certifica
pathfinding ni es addon de runtime. `read_neutral_map` verifica y lee datos
para integración futura. `fixtures/examples/floors.dvnav/` es exportación real.
`schemas/` valida estructura; comprobación de referencias, matrices, índices,
finitud, seguridad de rutas y hashes requiere validadores Python.

## Matriz comprobada

| Formato | Estado y límites |
|---|---|
| PNG/JPEG/BMP/WebP/TIFF | nativos probados con decodificador Pillow instalado; un plano, sin EXIF geográfico, animación/multipágina rechazada; no se deduce 3D |
| SVG | nativo seguro; shapes, paths M/L/H/V/C/S/Q/T/Z, transformaciones; arcos/texto, filtros, gradientes, strokes complejos, nonzero con agujeros y estilos externos limitados; diagnósticos; no DTD/URLs/scripts/foreignObject |
| TMJ/TMX | ortogonal nativo probado; tilesets locales, capas, objetos, flags, offsets, chunks, colisión poligonal; no isométrico/hexagonal ni formatos comprimidos fuera de decodificadores explícitos; exporte raster calibrado si falta soporte |
| OBJ | nativo (grupos, polígonos planos sólidos, negativos, escala/transform); materiales Kd opcionales; sin texturizado 3D ni colisión implícita |
| glTF 2/GLB | nativo estático con instancias, jerarquía, TRS/matrices, buffers locales/data URI; triangulares, sparse; Draco/meshopt y animación/skin no son lectura espacial completa |
| RAW/PNG 16-bit | nativos probados, opciones explícitas; agujeros no-data no interpolados; terreno dentro de presupuesto, no colisión automática |
| FBX, DAE, BLEND, STL, PLY | conversión opcional con consentimiento y Blender local; STL probado en 4.3.2; restantes dependen de operador/version/dependencias, **no verificados**; exporte GLB/OBJ si falla |
| 3DS | no lector nativo ni convertidor incluido; exporte GLB/OBJ desde herramienta local de confianza |
| Godot 4.x | exportador explícito probado headless 4.8 2D y 3D; shapes no contempladas advertidas |
| Unity/Unreal/otros | contrato dvmap y GLB/OBJ; no adaptador específico ejecutado |
| ZIP | entrada con --member, rutas relativas y límites; se preservan miembros consumidos, no una copia opaca del ZIP fuente |
| LDtk/GeoJSON/PDF/CAD/GIS | no implementados (adicionales opcionales); referencia raster/GLB/dvmap vía conversión externa |

Conversión Blender: opciones `{"trusted_conversion":true,"timeout":120}`,
ruta de Blender opcional. Solo fuentes de confianza. Subproceso con
`--background --factory-startup --disable-autoexec`, argv sin shell, directorio
temporal, timeout, cancelación, log acotado y límite de salida. No es sandbox
del sistema operativo: un formato complejo o un convertidor tiene riesgos;
no usar con fuentes desconocidas. Convierte a GLB geométrico, no preserva
animaciones/materiales; dependencias externas de formatos propietarios no se
garantizan. El fingerprint incluye fuente, opciones y GLB derivado; conversión
no determinista entre versiones puede requerir confirmar reimportación.
