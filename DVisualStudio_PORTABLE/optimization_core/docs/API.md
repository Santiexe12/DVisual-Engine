# Contratos O1 / API Python
Versiones: motor 0.1.0, mensajes JSON 1.0. El proyecto es independiente y usa paths relativos, JSON/GLB/BLEND sin pickle. Los esquemas en schemas/ son JSON Schema draft 2020-12; el validador stdlib aplica las palabras clave utilizadas y las guardas semánticas de Python validan hashes/referencias/rangos. No hace falta instalar jsonschema en un Python de emergencia.

## API principal
```python
from optimization_core import Project, OptimizationError
p = Project.create("proyecto")       # carpeta nueva; Project("proyecto") para reabrir
report = p.inspect("modelo.glb", {"blender": ""})
plan = p.plan(report, "mobile_light", {"ratio": .55, "lods": [.5, .25]})
result = p.optimize(report, plan, progress=lambda phase, value: print(phase, value),
                    cancelled=lambda: False)
validation = p.validate(result)
manifest = p.export(result, "glb", "files", "paquete_nuevo")
```
`inspect` copia dependencias locales y calcula SHA-256 de cada archivo, archivo principal y paquete de contenido. Solo el archivo elegido (no una carpeta/lote). El reporte incluye objetos con ID estable dentro del activo, nombre, padre, matrices, bounds, escala/ejes, geometría única, instancias, slots/primitives, triángulos de loop_triangles, vértices efectivos estimados (normal/UV/material/color), normales, UV, color, degenerados, duplicados por índices, aristas, pesos, rig, morphs, acciones y duración. Imágenes y roles reales, sampler, espacio, dimensiones, tamaño de payload medido y recuentos compartidos; estimación RGBA8+mips 4/3, no RSS/VRAM. Categoría sugerida por evidencia, no decisión irreversible.

`plan` es puro sobre AssetReport: budgets, pesos por área/densidad/importancia, límites por malla y exclusiones. `p.plan` verifica origen y hashes. `optimize` valida que el plan sea reproducible a partir de sus overrides; el worker usa copia, guarda variantes en staging seguro y exporta a formato solicitado. `validate` comprueba contrato y todos los hashes del resultado y fuente almacenada; también acepta thresholds opcionales con p95_relative/p99_relative/max_relative y source_contract con content_hash. Separación de quality_valid, budget_met y compatibilidad no probada. `get_result(id)` recupera resultado de disco. `export` copia artefactos verificados a carpeta nueva; format=None todos, o formato ya generado. layout=files único; los manifiestos se filtran correctamente para no referir a LOD inexistente. Un nuevo formato necesita plan nuevo y revalidación. Nunca sobreescribe.

También hay funciones públicas `inspect(source,options,project=...)`, `plan(report,profile,overrides)`, `optimize(source,plan,output_dir,project=...,report=...,options=...)`, `validate(result,source_contract,thresholds,project=...)` y `export(result,format,layout,destination,project=...)`. Todas comparten la implementación del proyecto.

## Settings / overrides
| Nombre | Semántica |
|---|---|
| category | auto, character, prop, vehicle, building, vegetation, scene |
| triangles | máximo total LOD0, 4–20M, null sin límite |
| ratio | fracción de original .001–1; combina con límite total |
| lods | hasta 3 fracciones decrecientes .01–.99 relativas a LOD0 |
| max_texture | lado 16–8192 o null; no ampliar |
| materials | meta máxima o null; no fuerza fusión de diferentes |
| max_influences | 1–8 o null, PC alto 8 explícitas; pesa pérdida |
| protected | lista de IDs del reporte; bloque geométrico, pesos, material/mapa compartido |
| importance | {id: .1–10}; prioridad en asignación |
| object_targets | {id: entero}; objetivos individuales con mínimos y exclusiones |
| geometry / textures | solo aquellas operaciones permitidas; booleanos |
| protect_edges / protect_face_hands | favorecer límites UV/material, aristas, regiones por nombres de grupos óseos; no garantía |
| clean_degenerate | opt-in estático para caras degeneradas; variante se valida; no soldar islas ni duplicados |
| drop_morphs_lod | niveles lejanos opt-in, solo morph estático sin otros bloqueos; no suprime clips animados; se registra si se acepta |
| dedupe / pack_orm | equivalencia estricta de contenido/interpretación y grafo; packing R AO G roughness B metallic si mapas compatibles; factores ausentes intactos |
| atlas | se reconoce como solicitud pero se devuelve aviso de exclusión; no atlas inseguro |
| p95_relative/p99_relative/max_relative | .006/.012/.025 por defecto, relativas a diagonal; p95≤p99≤max |
| bounds_relative | .015; deriva bounds por diagonal |
| uv_tolerance / normal_degrees | .04 en UV, 35° P95 de normales por defecto |
| weight_loss | .03 máximo descarte relativo por vértice, normalización; se conserva original si excede |
| samples / seed | 100–5000, semilla 17 predeterminada |
| formats | glb, fbx, obj, blend (lista no vacía) |
| allow_fbx_material_loss | false por defecto; opt-in explícito para PBR/alpha y mapas complementarios |
| options de job | blender ejecutable, timeout segundos (default 1800), force para invalidar caché |

No se eliminan huesos, manos ni capas. La reducción usa DECIMATE collapse y pesos interpolados localmente por colapso, no nearest global entre capas. Los morphs con topología intacta se conservan. Si el rig tiene componentes desconectados, si toda pieza está protegida o si la variante excede tolerancias de superficie/atributos/pose/contornos, conserva original o intenta reducción más suave. Los informes incluyen intentos y errores. No se promete calidad visual absoluta: distancia bidireccional BVH con distribución por área/zonas y muestras deterministas, no Hausdorff exacta. Comprobación de poses de clips (inicio/medio/fin, límite 24 estados) y hasta 8 morphs aislados/malla; rest/pivotes/jerarquía, nombres y duraciones en todos los clips; sin prueba física de motor de juego. 
Texturas usan filtro exacto de Character por área, gamma, alfa premultiplicado cuando aplicable, renormalización normal, cobertura alpha medida/guardada, PNG, sin nuevos JPEG ni upscaling. Mapas HDR, custom, tiling complejo o de usos ambiguos se preservan con advertencia. Niveles pueden tener el mismo número de triángulos por protección. Se informa el tamaño de cada archivo, no se declara ahorro de GPU por compresión.

## Proyecto, seguridad, fallos
```
project.json
sources/<content_hash>/<assets copiados>
reports/<fingerprint>.json
jobs/<UUID>/job.json, blender.log, staging/
results/<UUID>/result.json, glb/, fbx/, obj/, blend/, rig_LODn.json, lod_manifest.json
exports/
```
Bloqueo OS de escritor y un worker Optimization pesado a la vez, tanto Windows como POSIX (Windows pendiente de ejecución). Archivos JSON temporales con fsync/replace y directorios staging publicados por rename. Journal recupera commit completo no indexado y marca trabajo interrumpido en reapertura antes de nuevos trabajos. Cancelación cooperativa desde host y terminación grupo/PID del hijo (Windows taskkill del árbol propio). Sin shell, UTF-8, ruta temporal sin llaves. Fuente verificada por hash antes/tras trabajo. Caché de report/result por hashes de contenido, plan, código, dependencias reutilizadas, versión Blender; no se usa mtime como único criterio.
Errores con code, message, context, suggestion. Por ejemplo SOURCE_MISSING, UNSAFE_PATH, MISSING_DEPENDENCY, STALE_REPORT, INVALID_PLAN, ROUNDTRIP_FAILED, CANCELLED, PROJECT_BUSY, HASH_MISMATCH. No hay publicación si export/reimport o contrato fallan. Presupuesto incumplido no implica resultado corrupto. 
Límites iniciales: 2 GiB de fuente+dependencias, 512 archivos, 1.5M vértices únicos y 3M triángulos únicos, 8192 objetos, 2 GiB estimación de trabajo con poses, 4096² píxeles por mapa para resample en RAM (mapas mayores conservados/avisados), 2 threads Blender, hasta tres variantes y fallback. No es límite exacto RSS ni sandbox de Blender. Para datos extremadamente grandes divide deliberadamente activo, no escenas completas de mundo.

## Archivos y procedencia
Cada nivel actualiza rig_LODn.json con rig, morphs, clips/pesos medidos, matrices y unidad. Si la fuente trae rig.json se guarda byte a byte como rig_source.json; solo se produce rig.json de semántica Character actualizada si los nombres y padres coinciden exactamente (no se copian métricas viejas). Unidades y ejes en reportes. El manifiesto portable contiene hashes/bytes relativos, settings y versiones; los LOD van en archivos separados, fracciones sugeridas de pantalla no activan motores automáticamente.
