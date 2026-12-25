# Changelog
Resumen histórico reconstruido a partir de los informes de la versión de referencia; no implica que todas las funciones se hayan ensayado hoy.

## 0.22.3 RC — 2026-12-25
- Identidad estable DVisualStudio.Desktop para ventanas y accesos directos; recursos PE de icono/nombre y comando de relanzamiento.
- Captura asíncrona de stdout/stderr y decisión de cierre basada en código confirmado; los cierres normales no producen aviso falso.
- Preflight de AppID, propiedades HWND y acceso directo COM, pendiente de ejecución/observación en Windows real; no se fuerzan anclajes.
- Informe registra prueba de proceso con salida 0/7 y verificación de 934 archivos de app y 27.727 de runtime; runtime sin cambios.

## 0.22.2 RC
- Corrige UnicodeEncodeError CP1252 del preflight multimedia; UTF-8 en los subprocesos de diagnóstico. El informe conserva la validación del runtime en el registro de Windows aportado.

## 0.22.1 RC
- Preflight gráfico y multimedia del instalador; rollback previo a publicación del candidato; aislamiento de entorno y registros por instancia.
- El informe registra 184 pruebas de núcleo superadas, 29 omitidas, más verificaciones de integración. Las omisiones no son éxitos.

## 0.22 Standalone
- Runtime privado Windows x64, instalador transaccional y arranque sin consola; CPython, Qt/Tk, FFmpeg y voz CPU incluidos como software.

## 0.21–0.20
- Fluid/Liquid UI, temas, perfiles, búsqueda, favoritos; taller EDIE y utilidades integradas.
## 0.19–0.18
- Taller y catálogo de herramientas históricas asociadas a proyectos de juego.
## 0.17.1–0.17
- Motor visual, geometría y controles de visualización; correcciones de navegación/filtros.
## 0.16 A/B
- Gestor de proyectos, integración, diagnóstico, recuperación y publicación/exportación.
## 0.15–0.14
- HUD y bienvenida, guías iniciales, navegación de estudios.
## 0.13–0.10.1
- Voice Studio, adaptación Qt, NPC Drawer, Folder Optimizer y Workspace acumulativos.

## Empaquetado Alpha 0.22.3
- Integración de documentación, atribuciones y licencias de referencia.
- Limpieza de documentación histórica de entregas y registros; sin cambios en los motores.
- Instalador separado de Git, con manifiestos y hashes actualizados.
