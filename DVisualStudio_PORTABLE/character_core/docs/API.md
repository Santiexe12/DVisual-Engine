# API 1.4 (proyecto 1.2; eventos 1.0)
`from character_core.api import CharacterCore` — `CharacterCore(config=None | ruta.toml | dict)`.
`ref` es la ruta del proyecto, o su `project_id` si se abrió en esta instancia o está en `output_root`.

## Consultas (inmediatas)
| Método | CLI |
|---|---|
| `doctor(probe=True)` / `get_capabilities()` | `doctor [--no-probe]` / `capabilities` |
| `create_project(path, preset, seed)` / `open_project(ref)` | `create [ruta]` / `open P` |
| `list_presets(locale)` / `list_controls(ref, locale)` / `get_options()` | `presets` / `controls [P]` / `options` |
| `measure_character(ref)` / `get_rig(ref)` / `verify_project(ref)` | `measure` / `get-rig` / `verify` |
| `list_assets(query, {slot,license,kind}, page)` | `assets [--query] [--slot] [--page]` |
| `import_asset(path, slot, private=, unit=, up=, license_id=, author=)` → `{asset, warnings}` | `asset-import` |
| `import_asset_pack(path, private)` → `{imported, rejected}` | `asset-import-pack` |
| `save_preset(ref, archivo, nombre)` | `preset-save P F --name N` |

| `list_parts(ref, locale)` / `list_roles()` | `parts P` / `roles` |
| `set_part_override(ref, pieza, papel|None)` (inmediato, sin revisión) | `part-role P PIEZA PAPEL|default` |
| `list_materials(query, {category,uv_mode,source_type,installed}, page)` | `materials [...]` |
| `import_material(ruta, name=, category=, uv_mode=, tile_size_m=, license_id=, author=, source_url=, private=, normal_convention=, gloss_is_inverse_roughness=)` | `material-import` |
| `install_pack(id, source=None)` | `pack-install ID [--from ZIP]` |

## Cambios (devuelven `job_id`; cada uno crea una revisión)
| Método | CLI |
|---|---|
| `create_human(ref, preset, values)` | `generate P [c=v…] [--preset]` |
| `set_controls(ref, cambios, expected_revision)` | `set P c=v… --expected-revision N` |
| `set_height(ref, metros|None)` | `height P 1.80|default` |
| `randomize(ref, seed, strength, groups)` | `randomize P --seed N [--strength] [--group G]` |
| `reset(ref, ids_o_grupos)` / `revert(ref, revisión)` | `reset P nombres…` / `revert P N` |
| `apply_preset(ref, archivo)` | `preset-apply P F` |
| `set_rig(ref, game_engine|default|None)` | `rig P perfil|none` |
| `set_expression(ref, id, intensity)` / `set_pose(ref, id)` | `expression P id [--intensity]` / `pose P id` |
| `attach_asset(ref, asset_id, slot, options)` | `attach P ID [--slot --color --offset --rotation --scale --bind --hide-body]` |
| `remove_asset(ref, instance_id)` | `remove P I` |

| `import_character(modelo, ruta, unit=, up=, license_id=, author=)` → `{path, job_id, missing_files}` | `import-character F [P]` |
| `classify_parts(ref, {min_high_score,min_high_margin,min_medium_score})` | `classify P [--min-…]` |
| `define_region(ref, pieza, papel, faces=[[inicio,cantidad]]|box=[6 metros], label=)` / `remove_region` | `region` / `region-remove` |
| `apply_material(ref, pieza, material_id|"original", controles, generate_uv)` / `remove_material` | `material P PIEZA ID [c=v…] [--generate-uv]` / `material-remove` |
| `get_preview(ref, {glb,image,view,max_texture,width,height})` (sin revisión, con caché) | `preview P [--image]` |

Todos admiten `expected_revision` (CLI `--expected-revision`, obligatorio en `set`) y `--events`.
Trabajos: `subscribe`, `wait_job`, `job_status`, `cancel_job` (CLI `job-status P ID`, `job-cancel P ID`).
`revert` cubre deshacer y rehacer: copia la receta de cualquier revisión en una nueva.
`create_human` parte de los valores por defecto y conserva rig, ropa, expresión y pose.

## Piezas
IDs: `p-body`, `p-head`, `p-hands`, `p-skeleton`; `p-<instancia>` por prenda; `-c<n>` componente conectado, `-m<n>`
material de un objeto; `p-o<id>` objeto importado; `p-r<id>` región manual. `source`: `known_metadata` (sin
puntuación), `heuristic` o `user_override`. `confidence`: `high`, `medium`, `low`. Una corrección vale mientras no
cambie la topología de su malla (`stale_overrides` lista las que perdieron su pieza).

## Controles de material
`color`, `color_mode` (tint multiplica; recolor sustituye conservando luces y sombras), `gloss` 0–100, `relief`
0–200, `detail_size_cm` (solo repetibles), `transparency`; avanzados: `roughness`, `metallic`, `normal_strength`,
`alpha_mode`. Uno no disponible da `CONTROL_INVALID`. UV: `tileable` no se admite en piel, ojos ni boca; `human_uv`
solo en el cuerpo propio; `eye_uv` solo en ojos de MakeHuman.

Nodos: Principled BSDF; color en sRGB; oclusión, rugosidad y metal juntos en una textura lineal (R, G, B); normales
OpenGL (+Y). Comprobado en GLB: alfa OPAQUE/MASK/BLEND, oclusión y repetición (`KHR_texture_transform`).

## Exportación (trabajos sin revisión)
| Método | CLI |
|---|---|
| `list_export_profiles(locale)` (inmediato) | `export-profiles` |
| `analyze_character(ref, profile=None)` → `{audit, budget}` | `analyze P [--profile]` |
| `optimize_character(ref, profile, options)` → `{before, after, lods, budget, warnings}` | `optimize P [--profile] [--option c=v]` |
| `export_character(ref, formats, destination=None, profile, options)` → `{status, metrics, validation, files, warnings, folder}` | `export P --format F… [--out] [--profile] [--option c=v]` |

`status`: `complete` o `partial` (un formato opcional falló; está en `failed_formats` y no se entrega). Si falla el GLB
pedido, o todos, el trabajo termina en `EXPORT_INVALID`. Otros códigos: `BUDGET_NOT_MET`, `EXPORT_EXISTS`.
`get_rig` incluye ahora pose de referencia y equivalencias Mixamo. Detalle en docs/EXPORT.md.

## Resultado de un trabajo
`{revision, measurements, geometry, height_solution, assets{instancia: {slot, vertices, binding, weights,
material, delete_mask, fit, hidden_skin_vertices}}, pose, parts, materials, model, model_assessment}`.
`fit.status`: `no_major_intersection_detected` (no garantiza que no haya), `intersection_warning`,
`detached_warning`. Avisos como eventos `warning`: CLOTH_INTERSECTION, CLOTH_DETACHED, ASSET_MASK_REJECTED,
HEIGHT_NOT_REACHED, MATERIAL_SIMPLIFIED, SCALE_SUSPICIOUS.

## Mantenimiento (inmediatas)
| API | CLI | Devuelve |
|---|---|---|
| `clean_cache(p, max_mb=0)` | `cache-clean P [--max-mb N]` | `{removed, size_mb}` |
| `package_project(p, destino)` | `package P DESTINO` | `{path, revision}` |
| `export_diagnostics(zip, p=None)` | `diagnostics ZIP [P]` | `{path, files}` |
| `translations(locale)` | `translations --locale es` | `{clave: texto}` |

El resultado de un cambio incluye `cache.geometry`: `built` o `reused`.

## Errores y salida
`{code, message, suggestion, detail?}`. Salida: 0 bien · 2 entrada/recurso · 3 dependencia · 4 fallo · 5 cancelado.
Códigos: INVALID_INPUT, CONTROL_INVALID, REVISION_CONFLICT, PROJECT_*, JOB_NOT_FOUND, NOTHING_GENERATED,
ASSET_LICENSE_UNKNOWN, ASSET_CORRUPT, UNSUPPORTED_TOPOLOGY, RIG_INCOMPLETE, DEPENDENCY_MISSING,
MATERIAL_MAP_MISSING, MATERIAL_UNSUPPORTED, UV_INCOMPATIBLE, CONFIRMATION_REQUIRED, PART_NOT_FOUND,
PARTS_NOT_CLASSIFIED, MODEL_NOT_PARAMETRIC,
BACKEND_INCOMPATIBLE, BACKEND_TIMEOUT, GENERATION_FAILED, DOWNLOAD_FAILED, DISK_FULL, CANCELLED,
EXPORT_INVALID, EXPORT_EXISTS, FILE_ACCESS, PROJECT_BUSY, BUDGET_NOT_MET, INTERNAL_ERROR.

### Alpha 0.3 de la suite: borrador en vivo (U1)

El núcleo 0.5.0 conserva sus APIs y esquemas. `prepare_live(project_ref, changes, expected_revision, *, height_changed=False, height=None)` prepara una receta validada sin confirmar revisión. `commit_live(...)` confirma los mismos cambios y la altura en una sola transacción, con la guardia de revisión existente. `live_snapshot(project_ref, revision)` devuelve la ruta de la instantánea propia previa verificación de hashes. `export_character(..., expected_revision=None)` puede fijar de forma explícita la revisión. No se requiere migración de proyectos. Protocolo y uso del editor: [LIVE_CHARACTER_U1.md](LIVE_CHARACTER_U1.md).
