# ND3 — Registro de validación, 23/12/2026

Base exacta DVisual_Studio_NPC_Drawer_ND2.zip
SHA256 9c7808d0b42295c69fdfe06c9e5a199d0a6b4faeeef3ef580fbbf941d3234343.
Payload base c08ea04b65cedaa386d54443d8ef7fa608769f695ab8c657eb59e1c399bd7e78.
Se reutilizaron núcleo espacial, navegación, comportamientos, persistencia
y exportador de ND1/ND2. Integración: launcher.py, desktop_manager.py,
workspace/custom.py, workspace/model.py, workspace/studio.py y workspace/ui.py.
No se cambiaron los módulos Character, Motion, Animation, Facial,
Optimization ni Asset.

## Matriz de aceptación ejecutada

| Prueba | Evidencia | Resultado |
|---|---|---|
| T14 | Tk real 1366x768 y 1024x600: importación raster calibrada, área transitable, clicks canvas y nodos, reorder, undo/redo, búsqueda, duplicar, pincel, población, simulación, timeline draggable, cambio tema, zoom y paneles | OK |
| T15 | Escritura fallida simulada antes del manifest, cancelación, snapshot de guardado con edición posterior, restauración, calibración y undo, subset y dependencias | OK |
| T16 | Neutral JSON Schema, identidad/transform/orden, checksum alterado rechazado, diferencias, producción con isla inválida bloqueada; integración Godot 2D/3D headless | OK |
| T17 | Migración de catálogo W3 y orden intactos; launcher render real de siete módulos y proceso NPC Drawer real; integridad archivada en manifest | OK en Linux; Windows pendiente |

`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v`
ejecutó 33 pruebas, 7.166 s, OK (28 de regresión y 5 ND3).
Después de ajustes de UI se ejecutaron las 6 ND3 (1.391 s), incluyendo
calibración después de importar. Logs nd3-tests.log y nd3-tests-recheck.log.
Sin repetir suites ajenas. Sesión gráfica real por scripts tests/visual_nd3.py
y tests/launcher_nd3.py con Xorg dummy local, Tk 8.6, Python 3.13.5.
Logs nd3-visual.log, nd3-visual-recheck.log, nd3-visual-final.log,
nd3-launcher.log. Las ampliaciones de paginación, mini-mapa, grid, CSV NPC y clonado/undo se comprobaron en nd3-visual-pagination.log y nd3-visual-features.log. Export final: nd3-export-final.log. Primera sesión tuvo conflicto de doble clic con trazo;
se corrigió al usar Enter/Terminar explícito y se verificó. Un intento de
display falló por lock de Xorg; se usó otro display, no se simuló Tk.
Tk 9 del Python 3.12 de este entorno no tenía fuente usable; se utilizó
Python de sistema 3.13.5 con Tk 8.6, NumPy 2.2.4, Pillow 11.1.
Godot 4.8 Linux: nd3-godot.log y nd3-godot-recheck.log, 13 comprobaciones
PASS y 0 fallos finales. Primera ejecución detectó diferencia int/float
al comprobar días JSON, corregida en la agenda. Prueba de cierre/reapertura
del portal y recepción explícita de la señal de transición. No se ejecutó
ningún motor sobre mapas no confiables, solo fixture.

## Benchmark único

Registro original nd3-visual.log: Linux x86_64, CPU AMD EPYC 9V74;
10.000 segmentos parcialmente visibles y 1.000 rutas en biblioteca,
página 100, viewport efectivo 202 x 377 px (ventana 1024x600 después
de alternar paneles). 40 pan/overlay actual con Tk update_idletasks
y fondo en worker asíncrono. p50 9.035 ms, p95 10.998 ms, max 12.845 ms.
No es tiempo de render completo del mapa ni FPS garantizados.
RSS no medido en esta sesión. Se mejoró posteriormente restauración de
paneles, cache de geometría y reutilización de objetos; se verificó
funcionalidad sin repetir benchmark para seleccionar cifras. El recheck
confirmó canvas >250 px tras reabrir paneles. No se valida rendimiento
en hardware distinto, ni DPI Windows 125/150 %.

## Límites honestos de esta versión

- Windows x64: EXE estructuralmente verificado con script/hash y destino
  separados, ejecución real no disponible. Linux Tk y Godot sí ejecutados.
- UI: edición central, biblioteca paginada, propiedades, zonas, agenda,
  grupos y flujo completo de aceptación probados. Algunas operaciones
  avanzadas no tienen la misma profundidad del contrato aspiracional
  (hoja multicolumna configurable y arrastre de tangentes integral, árbol de
  carpetas jerárquico expandible y edición visual de todos los campos DSL).
  Timeline compacto paginado de cinco filas, tabla de nodos paginada de 100.
  Snap superficie/grid/segmento, mini-mapa derivado del mapa y CSV NPC
  con mapeo de nombre/XYZ, perfil y superficie más preview de filas.
  No es importador arbitrario de todas las columnas de aplicaciones externas.
  Se mantienen las APIs ND2 y formatos versionados para esos datos.
- Runtime Godot: soporte de planos 2D y mundo 3D, agentes reales de
  navegación; interacción/IA y reservas del juego se delegan mediante
  señales para no sustituir controladores de terceros. No certifica
  física final. No hay plugin Unity/Unreal ejecutado.
- Export subset conserva contexto espacial completo, no recorta capas
  de geometría irrelevantes para una selección. Modo producción exige
  guardar y bloquea el informe con errores; no afirma física certificada.
- Persistencia revisiones ND1 (límite de 10000 y aviso explícito), no
  eliminación automática de revisiones del usuario. Undo ND2 diffs
  acotados; geometría de editor conserva snapshots acotados de metadata
  y referencias de arrays. No se ha demostrado una sesión extrema de
  horas ni Windows.
