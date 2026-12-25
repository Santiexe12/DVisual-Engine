# D’Visual NPC Drawer — ND1 + ND2 + ND3 · NPC Drawer visual

Entrega acumulativa sobre **DVisual Studio Alpha 0.10 Asset A1+A2 COMPLETO**.
ND1 incluye el núcleo espacial reutilizable, ND2 navegación, rutas y
simulación, ND3 el editor visual aislado, registro en launcher W3 y
exportación neutral más adaptador Godot. No modifica los demás estudios.

- [Guía visual ND3](docs/ND3_GUIA.md)
- [SDK e integración Godot](docs/ND3_SDK.md)
- [Registro de aceptación y límites](docs/ND3_ACEPTACION.md)
- [Guía ND2 CLI](docs/ND2_GUIA.md)
- [Contratos ND2](docs/ND2_CONTRATOS.md)
- [Aceptación y benchmark ND2](docs/ND2_ACEPTACION.md)

Arranque directo: ABRIR_EDITOR.bat, o `PYTHONPATH=src python -m npc_drawer.ui`.
Se requiere Tk y las mismas dependencias de ND1. Los ejemplos están en
fixtures/nd2 y fixtures/nd3. 

## Inicio rápido (Windows x64)

Extraer el instalador completo, o extraer `DVisualStudio_payload.zip` a una
carpeta nueva sin ejecutar el instalador. Ir a `npc_drawer` desde CMD.
Python 3.11 o superior, NumPy 2.x y Pillow 10.4–13.x son dependencias del
motor. El módulo **no descarga ni instala** nada. No exige motor 3D ni GPU.
Para no tocar los entornos existentes, preparar un entorno separado, una sola vez:

```bat
py -3.11 -m venv "%LOCALAPPDATA%\DVisualDesktop\envs\npc"
"%LOCALAPPDATA%\DVisualDesktop\envs\npc\Scripts\python.exe" -m pip install --no-index --find-links "C:\rueda_local" "numpy>=2,<3" "Pillow>=10.4,<14"
ABRIR_NPC_DRAWER.bat diagnostics
ABRIR_NPC_DRAWER.bat import fixtures\map.png "%USERPROFILE%\mapa.dvworld" --options fixtures\raster-options.json
ABRIR_NPC_DRAWER.bat inspect "%USERPROFILE%\mapa.dvworld"
ABRIR_NPC_DRAWER.bat validate "%USERPROFILE%\mapa.dvworld"
ABRIR_NPC_DRAWER.bat preview "%USERPROFILE%\mapa.dvworld" "%USERPROFILE%\vista.png" --width 640 --height 480
ABRIR_NPC_DRAWER.bat export-neutral-map "%USERPROFILE%\mapa.dvworld" "%USERPROFILE%\mapa-neutral"
```

`C:\rueda_local` es una carpeta de wheels compatibles que el usuario
proporciona. Si ya tiene un Python con dependencias, puede definir
`DV_NPC_PYTHON` a su ejecutable. No hay wheels ni un entorno Python nuevo
distribuido en el ZIP. Para ejecutar el CLI desde cualquier terminal con Python
compatible y dependencias instaladas, entrar a la carpeta y usar:

```sh
export PYTHONPATH="$PWD/src"    # Linux
python -m npc_drawer --help
python -m npc_drawer import fixtures/floors.obj /tmp/floors.dvworld --options fixtures/mesh-options.json
python -m npc_drawer query-height /tmp/floors.dvworld 0 0
python -m npc_drawer preview /tmp/floors.dvworld /tmp/bridge.png --height-range 2.99 3.01
python -m npc_drawer export-neutral-map /tmp/floors.dvworld /tmp/floors-neutral
```

Salida JSON, errores tipados por stderr, código 2 ante entrada inválida; código
130 en Ctrl+C. `--progress` antes del subcomando muestra etapas. Siempre
seleccionar rutas de salida nuevas (no se sobrescribe PNG ni exportación).
`inspect fuente` informa capacidades potenciales, no certifica una lectura;
`inspect proyecto.dvworld` proporciona capas, superficies, pisos y diagnósticos
del documento real. `validate` verifica también integridad de los blobs.

### Operaciones espaciales

- Raster: guardar opciones de escala/origen/rotación o pares de referencia.
  Sin calibración se usa `map_unit`; jamás se inventan metros.
- Consultar pisos: `query-height` retorna todas las alturas en XZ, IDs
  independientes y procedencia. Filtrar con `--surface UUID`, `--level UUID`.
  En `preview`, secciones con `--height-range MIN MAX`, selección de pisos y
  overlays `--collision` / `--navigation`. `--bounds XMIN ZMIN XMAX ZMAX`
  delimita viewport; `--zoom-level N` usa pirámide dyádica de 2^N píxeles por
  unidad centrada en esos bounds, con tiles reutilizables al desplazar.
- `mask-color PROYECTO UUID R G B TOLERANCIA --seed X Y` crea sugerencia de región
  raster por umbral RGB/flood fill. Semilla en píxeles de vista (si hubo reducción,
  usar coordenadas reducidas). Sin semilla selecciona todos los píxeles coincidentes.
- `manual-polygon PROYECTO puntos.json walkable|obstacle --height Y` crea
  geometría manual en coordenadas XZ del mundo; no ejecuta navegación.
- `reimport FUENTE PROYECTO` conserva IDs/rutas de geometría correspondiente.
  Si cambia la fuente/opciones devuelve diff y exige `--accept-changes`
  para publicar. Superficies desaparecidas marcan referencias huérfanas;
  posiciones se conservan. Las coincidencias de geometría exacta tienen
  prioridad sobre ordinales. Cualquier asociación no exacta queda en revisión.
- `portable PROYECTO salida.zip`, `unpack ZIP NUEVO.dvworld`, `restore PROYECTO REV`,
  `recover PROYECTO [--revision REV]`. La recuperación no altera el puntero
  sin selección expresa. El manifest define la revisión publicada; el directorio
  de caché es prescindible. Si hubo caída con `.write-lock` residual, verificar
  que no hay escritor antes de eliminar el lock manualmente.
- `--limits presupuesto.json` ajusta los límites positivos de `Limits` en
  `src/npc_drawer/core/errors.py`. 256 MiB de entrada, 512 MiB expansión y
  memoria estimada, 32 M píxeles, 2 M vértices/triángulos, caché 128 MiB.
  Límite de memoria es estimación, no sandbox ni garantía de RSS.

Consultar [contratos](docs/CONTRATOS_ND1.md), [informe de aceptación](docs/ACEPTACION_ND1.md)
y [licencias](docs/LICENCIAS.md). Todos los comandos se ejecutan localmente.
