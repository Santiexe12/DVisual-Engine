# Alpha 0.10.1 · Folder Optimizer FO1

Base: Alpha 0.10 Asset A1/A2 COMPLETO.

- Añadido `folder_optimizer/`: contratos v1, escáner, adaptador de categorías Asset y candidatos PBR, reglas, duplicados, grafo Godot, planificador, seguridad, diario SQLite, ejecutor, recuperación, API y CLI. Archivos: `__init__.py`, `__main__.py`, `models.py`, `scanner.py`, `classifier.py`, `duplicates.py`, `references.py`, `planner.py`, `safety.py`, `journal.py`, `executor.py`, `recovery.py`, `service.py`, `cli.py`.
- Añadido `folder_optimizer/tests/test_fo1.py`, README, changelog, informe, métricas y avisos de dependencias.
- Añadido `ABRIR_FOLDER_OPTIMIZER.bat` como acceso CLI independiente.
- Ningún archivo preexistente modificado. Los 410 archivos del payload base se distribuyen íntegros; se conserva también el instalador base con sus fuentes y payload originales.
- No se alteró launcher, registro de estudios, workspace/temas, preferencias, Asset ni los demás estudios. No se incorporó UI, reescritura Godot ni integración FO2.

# Alpha 0.10.1 · FO2

- Nuevos: project.py, UI nativa `ui/{__init__,__main__,workflow,app}.py`, tests/test_fo2.py, TEST_REPORT_FO2.md y ABRIR_FOLDER_OPTIMIZER_GUI.bat. Motor Godot de planes compuestos, respaldo exacto, diario por paso y recuperación condicionada.
- Modificados (núcleo FO1): __init__.py (exportación API), service.py (adaptador project), cli.py (acciones project), references.py (protección adicional de nombres sensibles); se conserva el flujo general de FO1 y sus pruebas.
- Integración aditiva: launcher.py, desktop_manager.py, workspace/{custom,model,ui,studio}.py y test de migración afectado workspace/tests/check_w2.py. Se añaden el séptimo ID y su visibilidad sin reemplazar los seis estudios ni sus entornos. Desktop FO no instala paquetes.
- SUITE_MANIFEST.json actualizado. El instalador externo se recompila a partir de su fuente original sólo para incluir el payload, su hash y rutas de esta versión; el lanzador DVisualStudio.exe original no cambia. Se conserva la instalación Alpha 0.10 anterior.
- README y changelog actualizados. Las métricas de P15 se conservan de FO1, sin repetir el benchmark. Sin dependencias externas nuevas.
