# Acta técnica ND1 — verificación ejecutada

Base: `DVisual_Studio_Alpha_0.10_Asset_A1_A2_COMPLETO.zip`
SHA256 `a1dc726a1b7cf5a9928bb0f2dad9aa85ea779d41c577e7062022f5a54194ce87`.
Payload previo SHA256 `a22ec450dd8506977505d2a80b05fe68fd75ed8a75ea1f32f4e817df79833c75`.
El manifest de la base verifica 409 archivos originales. Se conserva el
contenido byte a byte de todos ellos; se amplía exclusivamente el manifest
del payload y se reconstruye el instalador con nueva huella y destino aislado.
No se fusionan estudios ajenos; la numeración se mantiene en 0.10 Asset + ND1.

## Resultado de la batería obligatoria

**14/14 pruebas en ejecución final, OK.** Registro literal `test-final.log`,
Python 3.12.16 Linux x86_64, NumPy 2.3.5 y Pillow 13.0.0.
Comando: `PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v`.
Los primeros registros se conservan, incluidos dos fallos de la propia prueba:
el código real rechazó el accessor malformado como GLTF_OFFSET, no uno de los
códigos esperados inicialmente; y un punto de validación de pan quedó fuera
del segundo viewport. Se corrigieron las expectativas/fixture, no se
eliminaron los asserts de seguridad ni de píxeles. Luego, los cambios comunes
de seguridad y caché motivaron la comprobación final focalizada de ND1.

| Criterio | Evidencia ejecutada |
|---|---|
| T01 raster, calibración y round-trip | 2 pruebas, giro 37°, origen [610,9,-120], escala .25, flip, calibración afín, error absoluto <=1e-5, color fuente exacto, máscara y polígono; PNG/JPEG/BMP/WebP/TIFF |
| T02 geometría | 2 pruebas, OBJ cóncavo con negativos y área real; GLB/glTF jerarquía, instancias, escala no uniforme/reflejada, consultas Y=2/7, sección real; transformación normal |
| T03 2D/terreno | 3 pruebas, SVG seguro con píxel real; TMJ/TMX, chunks negativos, GID espejo y colisión; RAW big-endian/PNG16, 15 celdas válidas y agujero no-data |
| T04 multi-nivel e intercambio | 3 pruebas, puente y calle independientes Y=3/0, edificio Y=4/0, isla aislada, sin walkability inventada; LRU y pan con reutilización de tiles; dvnav con IDs/arrays exactos y datos Godot |
| T05 rechazo de malformados | 1 prueba con múltiples casos: OBJ fuera de rango, GLB truncado, URI remota/escape, accessor desbordado, ciclo de nodos, límites raster, JSON NaN/versión futura, ZIP traversal/colisiones/ratio/enlace; SVG activo/DTD se rechaza en T03 |
| T06 persistencia/cancelación | 2 pruebas, token externo, snapshot, restore, recover, portable, reimportación tras quitar puente intermedio conserva IDs del edificio y nodo huérfano intacto; confirmación; cancelación antes de publicación y worker |
| CLI completo | 1 prueba end-to-end: inspect fuente, import, validate, inspect proyecto, preview PNG real y export-neutral-map verificado |
| Esquemas | 4 definiciones JSON Schema verificadas + 6 revisiones, 3 dvmap de entrada, 1 dvnav leído y validado (`schema-preview-verification.log`) |
| Godot | headless real Godot 4.8, escenas sintéticas 3D y 2D, resultado 0/0, importes posteriores comprobados; `godot-headless.log` y fuentes de fixture |
| Blender opcional | Blender 4.3.2, fuente STL sintética, consentimiento requerido y conversión real a GLB de 1 triángulo (`blender-conversion.log`) |

Los fixtures gráficos PNG están en `fixtures/preview/`. Son salidas del
motor sobre fuentes originales sintéticas; el log de generación incluye SHA256
de los PNG. El ZIP portable de ejemplo contiene proyecto verificable y
la carpeta dvnav contiene su exportación; no se ha probado sobre juegos reales.
Fixtures totales <1 MiB (no se distribuyen los insumos temporales del benchmark).

## Benchmark único ND1

`fixtures/benchmark.py`, ejecutado una vez con
`PYTHONPATH=src python fixtures/benchmark.py docs/benchmark.json`.
AMD EPYC 9V74, 9 CPUs lógicas visibles, Linux x86_64, perfil local, CPU.
Resultados de esa sesión, antes de pequeños refuerzos de validación y de
añadir el modo de pirámide alineado opcional; no representan una segunda
medición ni garantía en otro equipo. RSS muestreado cada 15 ms, por caso.

| Métrica | Raster PNG 2048² | OBJ 100.000 triángulos |
|---|---:|---:|
| Importación | 44,483 ms | 1299,234 ms |
| Guardado | 1,714 ms | 6,720 ms |
| Lectura/validación | 0,809 ms | 6,521 ms |
| Construcción BVH | 0,007 ms | 336,830 ms |
| Viewport inicial frío | 470,124 ms (1024²) | 5424,178 ms (512²) |
| Tiles fríos p50/p95 | 20,602 / 75,369 ms | 1325,559 / 1496,394 ms |
| Viewport caliente p50/p95 (5 lecturas) | 8,387 / 9,408 ms | 2,032 / 2,794 ms |
| Consultas de altura p50/p95 (100) | N/A | 0,171 / 0,468 ms |
| RSS base/pico | 47,23 / 84,92 MiB | 84,92 / 114,64 MiB |
| RSS adicional | **37,70 MiB** | **29,71 MiB** |
| RAM de tiles al final | 4 MiB | 1 MiB |

Objetivo orientativo <=512 MiB adicionales superado en ambas muestras.
El tiempo frío de la malla evidencia que debe ejecutarse por worker; no se
afirma render interactivo en tiempo real. El benchmark es sintético, sin
prometer rendimiento lineal para mapas con miles de componentes o texturas
complejas. RSS de pico observado en toda la sesión 114,64 MiB. Los decoders
pueden requerir memoria completa; límites se estiman antes de asignar recursos.

## Reproducir pruebas opcionales

Godot: preparar carpeta temporal vacía, copiar `fixtures/godot/project.godot`,
`fixtures/godot/test.gd` y `godot/dv_map_export.gd` a la misma raíz,
usar `godot --headless --path CARPETA --script CARPETA/test.gd`. La sesión
registrada usó carpeta temporal `/tmp/nd1godot` y escribió allí los dvmap;
script distribuido solo cambia destino a `user://map3.dvmap` / `map2.dvmap`,
que debe estar libre. Los dvmap reales se incluyeron en `fixtures/godot/`.

Blender: `python -m npc_drawer import fixtures/triangle.stl NUEVO.dvworld --options fixtures/conversion-options.json`.
Schema: instalar jsonschema opcional; `schemas/generate_schemas.py` regenera
los cuatro esquemas; validar JSON con `jsonschema.validate` y validación profunda
del motor. El API de exportación se prueba en la suite.

## Límites y pendientes

Windows x64 es plataforma objetivo; **no se ha ejecutado el nuevo EXE ni la
CLI en Windows**. Se comprueba el paquete/manifest y el PE generado
estáticamente desde el constructor original. Python 3.11 es mínimo declarado;
la ejecución fue 3.12. No se distribuyen dependencias adicionales. Las
limitaciones de formato se enumeran en CONTRATOS_ND1.md. ND1 es motor/CLI,
no GUI de rutas, ni ND2/ND3; no se inicia ninguna de esas tandas.
