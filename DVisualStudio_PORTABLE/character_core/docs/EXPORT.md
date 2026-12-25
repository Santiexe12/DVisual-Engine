# Exportación
## Qué contiene la carpeta
| Archivo | Contenido |
|---|---|
| `character.glb`, `character_LOD1.glb`… | un archivo por nivel (o un solo archivo con nodos `_LODn`, con `lod_layout=nodes`) |
| `gltf/`, `fbx/`, `obj/` | cada formato con sus texturas |
| `character_editable.blend` | la revisión completa, sin optimizar |
| `rig.json` | huesos, jerarquía, reposo local y global, semántica, nombres Mixamo, morphs y clips |
| `export_report.json` | antes/después, parámetros, pérdidas, validación, hashes y licencias |
| `CREDITS.md` | autoría y licencias |

Nodos con nombre estable (`body`, `hair`, `footwear`…) y `extras` con `part_id`, `role` y `lod`.

## Perfiles (metas orientativas de LOD0, no mediciones)
| Perfil | Triángulos | Textura | Materiales | Pesos por vértice | LOD | Atlas |
|---|---|---|---|---|---|---|
| `mobile_light` | 8–15 mil | 512 | 2–5 | 4 | 50 %, 25 % | sí |
| `mobile_balanced` | 15–30 mil | 1024 | 3–8 | 4 | 50 %, 25 % | no |
| `pc_balanced` | 30–60 mil | 2048 | 4–12 | 4 | 50 %, 25 % | no |
| `pc_high` | 60–120 mil | 4096 | libre | 8 | ninguno | no |
| `cinematic` | todo | original | libre | todos | ninguno | no |

Opciones: `triangles`, `max_texture`, `materials`, `max_influences`, `lods`, `hidden_body`, `atlas`, `jpeg_quality`,
`protect_face`, `morphs`, `morphs_last_lod`, `strict_budget`; y de exportación `lod_layout`, `pose_clips`, `overwrite`.
Un modelo que ya está por debajo de la meta no se amplía ni se reduce.

## Qué hace la optimización
- Trabaja en una copia. La revisión no cambia.
- Piel tapada por ropa: `remove_in_export` la elimina con las máscaras de las propias prendas; use
  `keep_for_customization` si el usuario va a quitar ropa en el juego. En el proyecto siempre está oculta, no borrada.
- Reducción por colapso de aristas de Blender, favoreciendo la cara. Cada LOD parte de la copia sin reducir. Los morphs
  se transfieren por la superficie; el último LOD no los lleva salvo `morphs_last_lod=true`.
- Cada malla tiene un mínimo; si la meta no se alcanza, se avisa en vez de romperla.
- Texturas: media por área (color en lineal, alfa premultiplicado, normales renormalizadas). JPEG solo en color opaco y
  si conserva 32 dB o más. Nunca se amplían. Sin KTX2/Basis.
- Atlas: solo materiales opacos o translúcidos compatibles; nunca piel, ojos ni texturas repetidas.
- El error de superficie (mediana, P95 y máximo, en reposo y dos poses) está en el informe.

## Comprobaciones de cada archivo
Estructura propia (índices, accesores, pesos, jerarquía, imágenes); validador de Khronos si está; y reimportación en una
escena limpia: triángulos, dimensiones (tolerancia: 1 mm o 0,1 %), huesos, morphs, y deformación en dos poses.

## Uso en motores
| Motor | Estado |
|---|---|
| Godot 4.5.1 (Linux, sin pantalla) | **Probado** GLB y FBX: mallas, esqueleto, morphs, clips, materiales y orientación |
| Unity, Unreal | No probados. Prefiera GLB con un importador glTF; el FBX sale en metros con +Y arriba |

- Los LOD no se activan solos: configure las distancias. `suggested_screen_height` es solo un punto de partida.
- Animaciones Mixamo u otras: `rig.json` da nombres equivalentes, pero la pose de reposo es en A (unos 43°). Hay que
  retargetear; renombrar huesos no basta.

## Pérdidas conocidas
- FBX: rugosidad y metal como valor medio, sin oclusión; el mapa ORM se entrega en `fbx/textures`. En Godot el pelo
  recortado llega como transparencia continua. Use GLB cuando pueda.
- OBJ: malla estática en reposo.
- Se exporta en reposo. `pose_clips` añade un clip por pose, para probar el esqueleto.
- La expresión activa del proyecto no viene aplicada: es un morph más.
- `.mhm`: no disponible.
- El validador de Khronos avisa de `NODE_SKINNED_MESH_NON_ROOT` (así exporta Blender) y de tangentes no incluidas (el
  motor las genera). No son errores.
