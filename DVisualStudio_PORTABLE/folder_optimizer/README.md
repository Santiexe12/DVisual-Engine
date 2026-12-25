# D’Visual Studio · Folder Optimizer FO1 + FO2 — Alpha 0.10.1

Motor local de archivos, API Python, CLI e interfaz Tk integrada en el launcher. La suite Alpha 0.10 (incluido Asset A1/A2) se conserva; sólo se amplía el registro de estudios y apariencia para Folder Optimizer.

## Abrir
Extraer todo el ZIP. Desde `DVisualStudio_PORTABLE`, usar Python 3.11+ (x64 recomendado en Windows):
```
python -m folder_optimizer --help
```
En CMD se puede usar `ABRIR_FOLDER_OPTIMIZER.bat --help` o sustituir `python -m folder_optimizer` por ese BAT en los ejemplos. El BAT no instala dependencias. Para abrir la interfaz, selecciona Folder Optimizer en DVisual Studio, ejecuta `ABRIR_FOLDER_OPTIMIZER_GUI.bat` en Windows o `python -m folder_optimizer.ui`. El instalador actualizado mantiene la instalación 0.10 previa y requiere el Python de Desktop; no es un EXE autónomo.

## Uso seguro
Ejemplos con carpetas de prueba controladas (sustituir los IDs por los devueltos). Elegir una raíz y un directorio de estado **separados**; el destino, cuando se requiera, debe existir y ser seguro. Mantener una copia de seguridad externa de activos importantes. No ejecutar sobre directorios controlados por otros procesos/usuarios.
```
python -m folder_optimizer --state-dir Estado scan "Biblioteca"
python -m folder_optimizer --state-dir Estado extensions SNAPSHOT_ID
python -m folder_optimizer --state-dir Estado list SNAPSHOT_ID --extensions ".tmp,bak,.tar.gz" --limit 100
python -m folder_optimizer --state-dir Estado analyze SNAPSHOT_ID
python -m folder_optimizer --state-dir Estado plan SNAPSHOT_ID quarantine --extensions ".tmp,bak"
python -m folder_optimizer --state-dir Estado validate PLAN_ID
python -m folder_optimizer --state-dir Estado execute PLAN_ID --dry-run
python -m folder_optimizer --state-dir Estado execute PLAN_ID --yes --digest DIGEST
python -m folder_optimizer --state-dir Estado history
python -m folder_optimizer --state-dir Estado report RUN_ID --items
python -m folder_optimizer --state-dir Estado restore RUN_ID --item ITEM_ID
python -m folder_optimizer --state-dir Estado execute RESTORE_PLAN_ID --yes --digest RESTORE_DIGEST
```
`scan` solo lee metadatos y registra el snapshot. El comando `plan` solamente guarda una vista previa: muestra motivo, identidad, rutas, riesgo, bloqueos y digest. Revisar los items antes del comando de aplicación. Se exige el digest exacto y `--yes`. El token de la API es de un solo uso y está ligado al plan. Si un archivo cambió, desapareció o el destino está ocupado, se omite; volver a escanear. Ctrl+C solicita cancelación cooperativa. No hay modificación sin confirmación.

### Selección, organización y duplicados
- Extensiones libres, comparación insensible a mayúsculas, coma/espacio/salto de línea; símbolos especiales `<dotfile>` y `<sin-extension>` entre comillas. El listado de extensiones cuenta sufijos finales; el filtro compuesto (.tar.gz) requiere coincidencia explícita. `*` no selecciona todo; `--all` es una selección independiente.
- Otros filtros: `--category`, `--min-bytes`, `--max-bytes`, `--since-ns`, `--before-ns`, `--folder`, `--name`; los tiempos son Unix ns. `--id` admite varios IDs de archivo explícitos. `--offset` / `--limit` paginan la lista. `scan --exclude` acepta patrones de ruta relativa repetibles; `--category-map map.json` acepta un objeto JSON que mapea extensiones finales a categorías.
- Acciones: `analyze`, `copy`, `move`, `organize_extension`, `organize_category`, `quarantine`, `delete`. El destino de copia/movimiento se define con `--destination`; organización admite raíz original o destino externo. Se conserva la estructura relativa por defecto; `--flat` aplana. Colisión: `skip` por defecto, `rename` / `keep_both` usan nombre alternativo determinista; nunca sobrescriben. `--clean-empty` solicita limpiar únicamente directorios que quedan vacíos tras movimientos.
- `duplicates SNAPSHOT_ID` / `analyze`: tamaño, filtro parcial cuando procede y SHA-256 completo por bloques; candidatos PBR y análisis Godot. La elección del ejemplar conservado admite `--prefer-folder`. Plan de duplicados: `plan SNAPSHOT_ID quarantine --analysis-id ANALYSIS_ID --all-duplicates`. Revalida el hash de los ejemplares antes de mutar, excluye hardlinks automáticos y protege candidatos PBR si el conjunto no está seleccionado completo.
- Reglas declarativas JSON: `validate-rules reglas.json`, después `plan ... move --destination "Destino" --rules reglas.json --extensions tmp`. Mayor prioridad primero, empate por ID. Ejemplo:
```json
{"schema_version":1,"rules":[{"id":"temporales","priority":10,"enabled":true,"predicates":{"extensions":["tmp"],"max_bytes":1048576},"destination":"Temporales","exclusions":["conservar/*"]}]}
```
No ejecuta código, comandos o expresiones. La categoría FBX se marca ambigua; Asset aporta vocabulario de formatos y agrupación PBR, sin cargar modelos.

### Cuarentena y recuperación
El estado por defecto vive en %LOCALAPPDATA%/DVisualStudio/folder_optimizer (Windows) o $XDG_DATA_HOME/DVisualStudio/folder_optimizer (Linux; ~/.local/share si XDG no está definido). Contiene SQLite y cuarentena por ejecución/item. Mantenerlo fuera de bibliotecas y de la instalación. Sin purga automática. La cuarentena en el mismo volumen no libera espacio físico; los informes separan bytes lógicos de estimaciones (desconocido cuando no puede medirse).

Si se interrumpe el proceso, al abrir se reconcilian operaciones pendientes. `recover` lista lo no resuelto; `report RUN_ID --items` muestra cada estado. Cuando se conservan ambos ejemplares verificados, elegir conscientemente:
```
python -m folder_optimizer --state-dir Estado reconcile RUN_ID ITEM_ID keep_both --confirm keep_both:RUN_ID:ITEM_ID
python -m folder_optimizer --state-dir Estado reconcile RUN_ID ITEM_ID finish_move --confirm finish_move:RUN_ID:ITEM_ID
```
No ejecutar ambas decisiones. Si hay discrepancia o faltan ambos, se registra intervención requerida: no borrar/restaurar a ciegas. Para restaurar con nombre ocupado, por defecto se omite; `restore RUN_ID --item ITEM_ID --collision rename` crea un nuevo plan. Restauración verifica hash y deja el historial enlazado. Las carpetas de estado no son un backup completo.

`purge RUN_ID --item ITEM_ID` crea un plan independiente para purgar cuarentena. Tanto `purge` como `plan ... delete` exigen, además del digest y `--yes`, `--permanent-confirm "BORRAR N ARCHIVOS B BYTES"` con texto exacto mostrado por el plan (irreversible). `trash` se rechaza: no existe backend de papelera certificado y nunca se sustituye por borrado.
```
python -m folder_optimizer --state-dir Estado report RUN_ID --items --format csv --output "Informe.csv"
```
JSON UTF-8 de forma predeterminada (también acepta `--json`); progreso a stderr (desactivar con `--quiet`). Código 0: éxito; 2: parcial, omisiones/bloqueos de items o cancelación; 3: bloqueo/validación; 4: fallo de ejecución. Revisar siempre el informe y el estado de los items; el plan, por sí mismo, nunca significa que se ejecutó.

## API y seguridad
`from folder_optimizer import FolderOptimizer`. Métodos `scan`, `analyze`, `build_plan`, `validate_plan`, `confirm`, `execute`, `restore_plan`, `restore`, `purge_plan`, `recover_pending`, `reconcile`, `page`, `select`, `history`, `operations`, `run_report` y `export_report`. `restore` recibe IDs explícitos y constituye la confirmación del llamador; para integrar UI, usar restore_plan/confirm/execute por separado. Contratos versionados en models.py; progreso mediante callback y cancelación con threading.Event. SQLite con transacciones cortas, synchronous=FULL, diario separado, escritor cooperativo único.

No se siguen enlaces, junctions, montajes ni archivos especiales para mutaciones; protección de ancestros, identidades, archivos de proyecto/configuración, credenciales e instalación. Publicación exclusiva sin sobreescritura, hash de destino y origen antes de eliminar. Si el sistema de archivos no admite la primitiva segura, se bloquea. No se garantiza defensa absoluta ante atacantes locales que modifiquen nombres simultáneamente. Copia entre volúmenes: temporal exclusivo, fsync, SHA-256 y publicación. Bloqueo de movimiento destructivo entre volúmenes Windows (ACL/ADS no certificados) y de casos POSIX detectados con metadata especial; usar copia no destructiva si procede. No se promete conservación universal de metadata. No se certifica almacenamiento en red ni UNC.

Adaptador Godot 4.x: referencias literales res:// y uid://, sidecars .import/.uid, grafo e incertidumbre dinámica/binaria. Las acciones generales FO1 no mutan proyectos Godot detectados ni reescriben referencias. FO2 dispone de una operación independiente, estrechamente delimitada, de reparación de referencias. Copiar recursos no protegidos a destino externo es posible. La caché de shaders se identifica como candidata, no se elimina automáticamente. Un recurso sin referencia estática no equivale a prescindible.

Dependencias nuevas: ninguna; biblioteca estándar y constantes/tablas de Asset suministrado. Sin red, telemetría, Blender, Godot ni administrador. Premisas y resultados de pruebas en TEST_REPORT_FO1.md.

## Interfaz FO2

Abre Folder Optimizer desde el launcher (también se puede ocultar y ordenar en Personalizar HUD). Utiliza los mismos temas, logo, escala de fuente y estado de preferencias. No escanea automáticamente. Selecciona una raíz, analiza metadatos, aplica filtros; la tabla conserva selección explícita entre páginas y la limpia al cambiar el filtro. Los botones de duplicados requieren un análisis completo y excluyen ejemplares conservados. Cambiar cualquier selección, raíz, acción o política invalida la vista previa.

La acción por defecto es cuarentena. El pie permite configurar destino y colisiones; no hay borrado mediante Delete. Previsualiza y revisa las operaciones, bloqueos y digest; puedes excluir filas y recalcular. En el plan marca confirmación para habilitar Aplicar. Para borrar/purgar se exige además la frase exacta. Historial permite restaurar, purgar, abrir cuarentena, exportar JSON/CSV, reconciliar casos recuperables y revertir un plan Godot. La pestaña Reglas crea/edita reglas declarativas, prioridad, habilitación e importación/exportación. Las reglas importadas no se ejecutan automáticamente. Guarda un preset con nombre nuevo y vuelve a importarlo cuando lo necesites.

La interfaz usa un worker único y colas (Tk sólo en el hilo principal), cancelación cooperativa, paginación de 100 filas y debounce de 250 ms. El filtro opera sobre índice de extensiones y metadatos; no calcula hashes. Al cerrar durante una operación, se solicita cancelación y se espera hasta 12 segundos; si el proceso termina antes de completar el item, el diario conserva la intención para reconciliación.

## Modo Godot (FO2)

1. Cierra Godot y cualquier proceso que pueda modificar el proyecto. El servicio pide confirmación explícita y no mata procesos.
2. Escanea la raíz exacta que contiene project.godot, sin exclusiones; no selecciones un subdirectorio, proyecto anidado ni puntos de montaje.
3. Activa Modo Godot; analiza referencias y revisa la tabla entrante/saliente, clasificaciones y riesgos.
4. Selecciona los recursos autónomos (imágenes/audio admitidos) y una carpeta existente dentro del proyecto. Selecciona la acción **Mover y reparar Godot**. Los sidecars se incluyen automáticamente; los conjuntos PBR detectados deben seleccionarse completos. No se mueve ni renombra un script, escena, modelo 3D, proyecto, addon ni binario desconocido. Los destinos ocupados se bloquean; no hay sobrescritura o cambio de extensión.
5. Previsualiza el plan compuesto y sus diffs. Excluir un recurso principal recalcula su grupo de modificaciones; no se excluye aisladamente un sidecar o una referencia necesaria. Cualquier incertidumbre, referencia dinámica, binario no cubierto, ruta insegura, fuente cambiada, archivo protegido o conflicto bloquea la operación. No promete demostrar ausencia de referencias en código arbitrario.
6. Confirma el plan y el cierre de Godot. Se revalida el inventario, las identidades y hashes. El diario SQLite conserva los textos originales exactos antes de reemplazarlos. Publicación no-clobber, enlaces/temporales propios verificados, pasos durables y comprobación posterior de grafo/UIDs. No hay atomicidad multiarchivo. Los res:// de importación generados se dejan para regeneración por Godot; no se modifica .godot.
7. Si hay fallo intermedio o cancelación se intenta rollback condicionado. Si hay discrepancia, se conservan los archivos y se marca RECOVERY_REQUIRED. Al abrir, se informa de transacciones pendientes; para recuperarlas selecciona Historial → Recuperar pendientes y confirma el cierre del editor. No se borran archivos ajenos. Los respaldos exactos de texto viven en el diario local; conservarlo. Para revertir una ejecución confirmada, Historial → Revertir Godot, revisa y confirma el nuevo plan. Si se editó algún archivo después o hay referencias nuevas incompatibles, se bloquea.
   
Cobertura textual: tokens literales de .tscn/.tres, load/preload/ResourceLoader.load de GDScript, propiedades de configuración admitidas y source_file de .import; UID y sidecars intactos, UTF-8/BOM y finales de línea preservados. Se bloquean formas no admitidas, scripts/configuración externos y binarios no interpretados. El adaptador está deliberadamente restringido a los formatos autónomos de ASSETS en project.py, hasta 2 MiB por texto, 32 MiB de lectura textual por proyecto y 500 pasos. El destino debe existir. En Windows se intenta verificar ausencia de ADS y equivalencia del descriptor de seguridad; si no se puede comprobar, se bloquea. El entorno de prueba fue Linux, no se certifica Windows nativo.

CLI de proyecto, mismo motor:
```
python -m folder_optimizer --state-dir Estado project-plan SNAPSHOT_ID --move assets/roca.png nuevo/roca.png
python -m folder_optimizer --state-dir Estado project-execute PLAN_ID --yes --project-closed --digest DIGEST
python -m folder_optimizer --state-dir Estado project-history
python -m folder_optimizer --state-dir Estado project-report RUN_ID
python -m folder_optimizer --state-dir Estado project-recover --project-closed
python -m folder_optimizer --state-dir Estado project-rollback RUN_ID
```
El último comando produce un nuevo plan; aplica únicamente con project-execute y su huella. No inicia Godot.

## Validación y límites de entorno

Lee TEST_REPORT_FO2.md y TEST_REPORT_FO1.md. P15 se midió una vez en FO1. En el entorno sin display se verificaron comportamiento del worker, filtros/selección, ejecución y recuperación con archivos reales de fixtures y migración del launcher, pero no fue posible abrir Tk nativo; la prueba gráfica opcional está incluida para el equipo con pantalla. No se certifica instalador Windows nativo; se recompiló la fuente original del stub con payload y hash actualizados.
