# Integración de la interfaz
- Recomendado: llamar la CLI como subproceso (ver examples/ui_client.py); así la interfaz no carga el núcleo.
- Arranque: `doctor` → si `ready` es falso, mostrar `suggestions`; `setup` requiere confirmación del usuario
  (descarga ~46 MB).
- Construir los deslizadores desde `controls`; usar `category`, `min`, `max`, `default`, `value` y `label`.
  No inventar controles ni mostrar metros donde `unit` es `relative`.
- Cada cambio cuesta un arranque de Blender (segundos): enviar varios juntos al soltar, no en cada movimiento.
- Guardar `revision` y enviarla en `--expected-revision`; ante `REVISION_CONFLICT`, volver a `open`.
- Cancelar: `job-cancel P ID` (el ID llega en el primer evento). Si ya se confirmó, responde `succeeded`.
- Identificadores de expresiones, poses, rigs y slots: `options`. Catálogo: `assets`.
- Para ropa real: ofrecer `pack-install makehuman-system-assets` (`doctor` → `wardrobe.pack`), avisando de los 281 MB.
- Mostrar los eventos `warning` junto a la prenda (`part_id` es la instancia).
- `height P metros` para estatura exacta; el control `height` es relativo y la anula.
- Malla externa: pedir unidad (OBJ), licencia y slot; dejar ajustar posición, giro y escala y releer `fit`.
- `--hide-body` solo tras confirmación explícita del usuario.
- Vista 3D: `preview` devuelve `result.folder` con `character.glb`. Los materiales del GLB se llaman como su
  `part_id`: sirve para seleccionar piezas al pulsar. `--image` tarda más; no pedirla en cada cambio. Miniaturas de
  recursos: `thumbnail_path` (PNG con extensión .thumb).
- Panel de materiales: construirlo con `parts[].material.controls`; ocultar o explicar (`reason`) los no disponibles.
  Los de nivel `advanced`, en modo avanzado. Cada `material` sustituye todos los controles de la pieza: enviar el
  conjunto (`material.values` más el cambio).
- Subpiezas (`parent_id`): lo particular gana a lo general (región > componente > pieza).
- Mostrar `requires_review` y los `candidates` con su evidencia; corregir con `part-role`. No enseñar `score` como
  porcentaje de acierto.
- `CONFIRMATION_REQUIRED` al importar materiales: preguntar al usuario y repetir con la opción que indica.
- Exportar: llenar perfiles y opciones desde `export-profiles`; mostrar `metrics.before/after`, `lods` y `budget`.
  Enseñar todos los `warnings` (pérdidas de FBX/OBJ, licencias privadas). `strict_budget` es una casilla, no el
  valor por defecto. Es la operación más lenta (decenas de segundos): usar `--events` y permitir cancelar.
- No presentar los LOD como automáticos ni la memoria estimada como rendimiento medido.
- Personaje importado: desactivar lo que `model_capabilities` marque no disponible y mostrar su `reason`.
- Coordenadas: metros, +Z arriba, el personaje mira a -Y, pies en z=0.

- Textos: `translations es|en` da `message_key`, `error.<código>`, `control.<id>` y `control.<id>.help`.
- Vista previa: aplicar la espera (debounce) en la interfaz; una petición nueva cancela las anteriores sin terminar
  del mismo proyecto. Comparar `revision` antes de mostrarla.
- "Guardar copia": `package`. "Informar un fallo": `diagnostics`. Ajustes de espacio: `cache-clean`.

## Ejemplo real y salida esperada
    $ character-core create heroe --preset athletic      # salida (recortada): {"project_id": "char-…", "revision": 0}
    $ character-core generate heroe --events             # una línea JSON por evento; la última: "event": "completed"
    $ character-core pose heroe arm_flex                 # salida (recortada): "cache": {"geometry": "reused"}

## Disposición del proyecto
`project.json` (verdad), `revisions/N/{character.blend, mesh.npz, state.json, rig.json}`, `assets/<id>/`,
`reports/{events.jsonl, jobs/}`, `source/` (original importado), `cache/{preview,optimized,stage}/` (regenerable), `exports/`, y `overrides/`, reservada.
`mesh.npz` (float32, metros): `body`, `master`, `asset_<instancia>` y, con pose, `posed_body`, `posed_<instancia>`;
en modelos importados `object_<id>`. `faces_<part_id>` (int32): índices de cara de cada pieza en su malla.
