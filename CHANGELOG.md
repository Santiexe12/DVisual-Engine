# Changelog
Resumen histórico reconstruido a partir de los informes de la versión de referencia; no implica que todas las funciones se hayan ensayado hoy.
## Beta 0.31.2 · Instalación en Windows

- Usa recursos de icono DIB de 32 bits para los tamaños de Explorer y conserva el engranaje original; comprueba la extracción nativa de iconos usando el índice de los accesos directos.
- El bloqueo temporal del indicador de progreso ya no interrumpe la preparación ni las verificaciones de bibliotecas.

## Beta 0.31.1 · Identidad visual

- Restaura el logotipo original de engranaje azul en el instalador Windows, lanzadores, ventanas de la suite e integración gráfica de Linux. Conserva las funciones de Beta 0.31.

## Beta 0.31 · Face Map (experimental)

- FF1–FF5 añaden anotaciones, vistas progresivas, ajuste hm08, pistas de actuación, integración con tres estudios y exportación GLB.
- [Guía](FACE_MAP.md) · [English](docs/face-map/EN.md) · [Pruebas y límites](docs/face-map/QA.md)


## Beta 0.30

- Evita cerrar Inicio durante operaciones del gestor y permite terminar la grabación antes de cerrar la ventana.
- Corrige la selección del día en patrullas semanales que cruzan la medianoche.
- Valida tipos de perfiles, limita la biblioteca a 32 perfiles y aplica el máximo de 128 recursos por lote.
- [Guía y verificación](docs/BETA_030.md)


- 0.29 · Production Studio añade comparación de mallas, perfiles de control de calidad, informes, recuperación de revisiones, ejercicios y captura local en Qt.
- 0.28 · Engine Connect añade un complemento para Godot 4, exportación de la escena activa a GLB y patrullas con horarios, diálogo y asignación de animaciones.

## 0.27 Alpha — Unified Workflow

- Acceso directo al gestor desde Inicio, plantillas Pulso y vacía, lotes cancelables, arrastre Qt, atajos y aviso de recuperación.
- Transferencia rápida entre receptores compatibles. La exportación recuerda el último perfil y muestra nombres, revisiones y tamaño.
- Escena Godot 4 incluida en el inventario de publicación. Modelos, audio, imágenes, rutas y marcadores se conservan separados del proyecto original.
- Ahorro opcional para reducir buffers de lectura y limitar hilos de cálculo.

## 0.26 Alpha — Amateur HUD (2026-12-28)

- Selector inicial bilingüe y preferencia local compartida entre estudios.
- Guía contextual, acceso a controles avanzados y ejemplos Pulso en los nueve estudios.
- Atajos para dibujar rutas, asignar un NPC a una ruta única y analizar una carpeta tras seleccionarla.
- Compatibilidad de estados de controles Qt con Optimization y secuencia de filtrado y análisis en Folder Optimizer.

## 0.25 Alpha — D’Visual Engine (2026-12-26)
- Nueva identidad pública: Workspace, títulos de estudios, selector bilingüe, instaladores y documentación. El icono original aprobado para la edición pública y los nombres individuales de los estudios se conservan.
- Identificadores de sistema y rutas de datos estables; nuevo instalador Windows DVisualEngine_Setup.exe, nombre visible de acceso directo actualizado, paquete Debian compatible con el anterior.
- Sin nuevos módulos, dependencias, cambios en formatos de proyectos ni modificación de licencias. La publicación debe ser un commit adicional sobre Alpha 0.24, sin reescribir historial.
- [Guía de actualización](docs/REBRAND_025.md) y [verificación](docs/REBRAND_VERIFICATION_025.md); la instalación nativa continúa pendiente.

## 0.24 Alpha — internacionalización (2026-12-25)
- Español e inglés seleccionables en Ajustes y persistentes por usuario, con búsqueda bilingüe.
- Catálogo local compartido por Workspace, nueve estudios, guías y las veinte herramientas D’evil/EDIE; adaptadores de presentación Qt/Tk.
- Selector en instaladores Windows/Linux, progreso, avisos de arranque y diagnósticos localizados; códigos de diagnóstico y datos de proyectos sin migración.
- Sin dependencias nuevas; se mantienen el aislamiento, SHA-256, perfiles de bajo consumo, GPL-3.0-or-later y los avisos existentes.
- Validación de interfaz Qt5 sin cámara ni motores externos, pruebas de catálogo e integridad. La cobertura de mensajes dinámicos heredados y la instalación nativa quedan documentadas en [I18N](docs/I18N.md); versión Alpha, no estable.

## 0.23 Alpha — edición open source (2026-12-25)
- Procedencia y hashes de los assets CC0, temas procedurales y datos sintéticos NPC.
- Excluye materiales históricos sin autorización y usa un icono provisional. Media Studio conserva el uso de archivos propios sin requerir pistas de demostración históricas.
- Inventarios Windows/Linux, textos y referencias exactas de terceros. Licencia GPL-3.0-or-later autorizada para código propio y alcance documentado; avisos de terceros conservados.
- Instaladores online pequeños: dependencias fijadas por URL, tamaño y SHA-256, preparadas en runtime privado, sin redistribuir bibliotecas.
- D’evil/EDIE se conserva, sin recursos Zombodia. No se publica el runtime histórico offline.
 
## 0.23 Alpha — 2026-12-25
- Paquete Debian amd64 para Mint 22.x y Ubuntu 24.04 LTS con runtime privado nativo, launcher ELF, icono e identidad de escritorio.
- Preparación de voz, FFmpeg/FFprobe, diagnóstico, ejecución de estudios y modo clásico compatibles con Linux.
- Un código fuente; los empaquetados de Windows y Linux se construyen por separado. Se conserva el runtime Windows y la instalación anterior.
- Pruebas y límites documentados en docs/VERIFICATION.md.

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
