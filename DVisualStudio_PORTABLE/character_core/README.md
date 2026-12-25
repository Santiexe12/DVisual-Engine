# D'Visual Character Core 0.5.0 (alfa) — tandas A a E

Núcleo local, sin interfaz, que crea un humano editable con **MPFB2 2.0.18 dentro de Blender**, lo personaliza,
viste, articula y colorea con materiales PBR, lo guarda en un proyecto con revisiones, lo exporta
optimizado a GLB, glTF, FBX u OBJ y lo expone por API Python y CLI. Sin cuentas, nube
ni telemetría.

## Requisitos
- Python 3.11 y Windows 10/11 x64 (ver "Plataformas probadas").
- Blender 4.2 o posterior (se recomienda 4.5 LTS), instalado aparte. No se descarga solo.
- ~46 MB de descarga para MPFB2 (una vez, orden explícita) y ~80 MB instalado.

## Instalación en Windows
    powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
Opciones: `-Blender "C:\...\blender.exe"` y `-MpfbZip mpfb2-2.0.18.zip` (sin red).

En Windows, arranque y diagnóstico después de instalar: `.venv\Scripts\character-core.exe doctor`.

## Instalación en Linux
    sh scripts/install_linux.sh --bpy-python /ruta/venv-bpy/bin/python   # o --blender /ruta/blender

## Instalación manual (Linux o Windows)
    python3.11 -m venv .venv && . .venv/bin/activate
    pip install --require-hashes -r requirements.lock
    pip install --no-deps .
    character-core setup            # o: setup --from <ZIP de la etiqueta v2.0.18 | carpeta src/mpfb>
    character-core doctor

Alternativa a Blender de escritorio: otro venv con `pip install bpy==4.5.*` e indicar su intérprete en
`CHARACTER_CORE_BPY_PYTHON` o en `backend.bpy_python`.

Con varias instalaciones se usa: la elegida en la configuración; si no, `CHARACTER_CORE_BLENDER`; si no,
PATH y carpetas estándar, prefiriendo una versión probada. `doctor` muestra todas las encontradas.

## Uso
    character-core create heroe --preset athletic
    character-core generate heroe
    character-core height heroe 1.80
    character-core assets
    character-core attach heroe <asset_id> --color "#553322"
    character-core expression heroe smile
    character-core pose heroe knee_bend
    character-core verify heroe

El `character.blend` de `revisions/N/` se abre en Blender (para editar sus formas, con MPFB instalado).

## Ropa, pelo y pieles reales
El paquete incluye solo ojos. El resto se instala, una vez y de forma explícita, desde el paquete oficial CC0:

    character-core pack-install makehuman-system-assets     # unos 281 MB, verificado por SHA-256
    character-core assets
    character-core materials --category skin

Sin red: descargue el ZIP (URL en `materials/index.json`) y añada `--from archivo.zip`. Trae 55 recursos (12 trajes,
6 calzados, 10 peinados, 2 sombreros, cejas, pestañas, ojos, dientes) y 31 pieles y colores de ojos.

## Piezas y materiales
    character-core parts heroe                               # piezas, evidencia y controles de cada una
    character-core material heroe <pieza> <material_id> color=#7a1f1f gloss=60 relief=120
    character-core material heroe <pieza> original color=#7a1f1f color_mode=recolor
    character-core part-role heroe <pieza> outerwear         # corrección; `default` la quita
    character-core region heroe p-body --role body_skin --box -1 -1 0 1 1 0.5 --label Piernas
    character-core preview heroe --image                     # GLB ligero e imagen, en cache/preview/

Incluidos: 4 materiales con texturas reales a 512 px (algodón, vaquero, lana, cuero; ambientCG, CC0) y 10
paramétricos sin texturas. Otros 10 de ambientCG a 1K se instalan con `pack-install <id>`. Los suyos, con
`material-import`: lo ambiguo (convención de normales, mapas de brillo) se pregunta, no se adivina.

## Personajes externos
    character-core import-character modelo.glb proyecto      # GLB, glTF, FBX; OBJ exige --unit

Se conservan esqueleto, pesos, morphs, UV y materiales, y el original queda intacto en `source/`. Se pueden
clasificar piezas y cambiar materiales; la anatomía, la ropa y la pose no (ver `model_capabilities`).

## Exportar
    character-core analyze heroe --profile mobile_light       # métricas, sin modificar nada
    character-core export heroe --format glb --format fbx --profile mobile_balanced --out salida
    character-core export heroe --profile pc_balanced --option pose_clips=true --option max_texture=1024
    character-core export-profiles

Cada archivo se reimporta y se compara antes de entregarlo. Perfiles, contenido de la carpeta, uso en motores y
límites: docs/EXPORT.md. Opcional: indique el validador oficial de Khronos en `CHARACTER_CORE_GLTF_VALIDATOR`.

## Alcance y límites
- Solo adultos: la edad aparente empieza en el equivalente a unos 25 años.
- Clasificación: las piezas propias usan sus metadatos. En modelos ajenos la puntuación es heurística, sin precisión
  medida; un nombre solo nunca da confianza alta y lo dudoso queda `unknown`. Una malla fusionada no se segmenta
  sola: se corrige a mano o se definen regiones por caras o caja.
- Materiales: un trabajo por cambio. Sin desgaste ni suciedad (no hay máscaras), emisión, barniz ni dispersión bajo
  la piel; si un material importado los tenía, se avisa. La rugosidad de la ropa de MakeHuman es supuesta: su
  formato no la declara. El tamaño físico de varias texturas es estimado (`tile_size_estimated`).
- La API `get_preview` sigue devolviendo una vista estática reducida. El cliente de la suite Alpha 0.3 usa un visor 3D residente; consulta [LIVE_CHARACTER_U1.md](docs/LIVE_CHARACTER_U1.md). Para usar el personaje fuera, `export`.
- Las prendas `.mhclo` se reajustan en cada cambio. Las mallas externas no: se colocan a mano y se informa si
  atraviesan la piel o están separadas (comprobación aproximada, solo en reposo).
- Las expresiones son shape keys del motor, no el juego ARKit. Las poses son de prueba: no apoyan los pies.
- Capas de ropa: en el orden en que se añaden. Hay miniatura si el recurso la trae.
- La semilla reproduce la variación con esta versión del núcleo; para conservar una forma use un preset.
- Un trabajo pesado a la vez por proceso y un solo escritor por proyecto. Materiales, expresión y pose reutilizan
  cuerpo, esqueleto y ropa ya ajustados; forma, estatura, rig o prendas los recalculan. Cada cambio arranca Blender
  (unos segundos) y cada revisión guarda su propio `.blend` (decenas de MB con ropa).
- Capas sin colisión entre sí: un calcetín puede asomar a través de un pantalón.
- Si se mata el proceso principal, su trabajo queda anotado como `running`; la revisión confirmada no cambia.
- `generate` comprueba que MPFB2 exista; la huella completa la comprueban `setup` y `doctor`.

## Recorrido completo, caché y diagnóstico
    python examples/end_to_end.py salida --pack makehuman_system_assets.zip --external modelo.glb
    character-core cache-clean heroe                    # o --max-mb 500
    character-core package heroe copia                  # proyecto portable, solo la revisión actual
    character-core diagnostics diag.zip heroe           # entorno y registros sin rutas privadas
    character-core translations --locale en             # claves ES/EN

## Privacidad y archivos ajenos
Todo es local; la red solo se usa en `setup` y `pack-install`. Ver SECURITY.md para lo que se valida y lo que no.

## Dónde queda cada cosa
Configuración: el TOML que se pase con `--config`. Programa (MPFB2, perfil de Blender, biblioteca):
`CHARACTER_CORE_HOME`, o `%LOCALAPPDATA%\character_core`, o `~/.character_core`. Proyectos: donde se creen; caché
regenerable en `proyecto/cache/`.

## Plataformas probadas
Linux x86_64 con el módulo oficial `bpy` 4.5.18 y 5.0.1. **No probado:** Windows, el ejecutable
`blender`/`blender.exe` real y el script de PowerShell (solo su sintaxis). Ver docs/TEST_REPORT.md.

## Desarrollo
    pip install -e ".[test]" && pytest
Sin backend, las pruebas reales se omiten con motivo.

Contribuir: CONTRIBUTING.md. Créditos: THIRD_PARTY_NOTICES.md y assets_manifest.json.

Actualizar desde una tanda anterior: reinstalar el paquete (`pip install --no-deps .`); no hace falta repetir `setup`. Los proyectos se
convierten al guardar; ejecute `classify` para analizar las piezas de una revisión antigua.

Licencia: GPL-3.0-or-later. Ver THIRD_PARTY_NOTICES.md y docs/LICENSE_AUDIT.md.
