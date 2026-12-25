# Alpha 0.12 — Qt Interface (tanda única)

## Uso en Windows

- Extrae **todo** el ZIP; ejecuta el instalador, o usa DVisualStudio_PORTABLE.
- Cierra las ventanas de la versión anterior. Ejecuta Activar_Qt.exe una vez.
  Confirma la descarga de PySide6 Essentials 6.8.3 y su dependencia Shiboken6.
  No se requiere una suscripción ni tarjeta. Se necesita Python 3.11 x64.
  Los paquetes se descargan de PyPI en un entorno separado
  (%LOCALAPPDATA%\DVisualDesktop\envs\qt-ui); no están incluidos en el ZIP.
  Para instalación sin red, coloca las ruedas CPython 3.11 x64 compatibles en
  wheelhouse junto a DVisualStudio.exe antes de activar.
- Abre DVisualStudio.exe; verifica Alpha 0.12 · Qt en Workspace.
- Para regresar al motor original usa DVisualStudio_Clasico.exe. El launcher
  propone reintentar con el motor clásico si el proceso de un estudio acaba con error.
- Los requisitos de cada estudio siguen siendo los anteriores (Blender, MPFB2,
  NumPy, Pillow, MediaPipe, etc.). Qt no los sustituye.
- Registros: %LOCALAPPDATA%\DVisualDesktop\logs\ui-engine.log,
  qt-setup.log, launcher-error.log, y <estudio>-editor.log.

## Diseño técnico

Capa de presentación compatible acotada a los contratos de la aplicación. Los
controles, diálogo, evento, temporizador y gráficos se implementan mediante
objetos Qt; no se dibuja Tkinter dentro de Qt. Las importaciones clásicas de los
controladores son adaptadas solo en el proceso Qt. El motor original continúa
disponible en procesos clásicos. Se reutilizan los controladores de los ocho
estudios y Workspace, y se conservan sus datos, acciones y APIs. No es una
reescritura total de los controladores con nuevas clases Qt independientes.
Los visores OpenGL reutilizan sus renderizadores; su alojamiento Qt incorpora
compatibilidad de ventana nativa. No se redistribuyen binarios Qt.
Los entornos separados deben tener la misma arquitectura de Python 3.11 x64.
La interfaz permite personalizaciones W4: fondo, opacidad, iconos, temas,
música, disposición y estilo tipográfico con las preferencias existentes.
El motor Qt no modifica archivos de proyecto por el mero hecho de abrirlo.

## Comprobaciones efectuadas (Linux)

- Qt 5 / PySide2 real, plataforma offscreen: construcción de Workspace y las
  ocho interfaces existentes, sin errores de callback durante el arranque.
  Motion se construyó con un objeto de presentación simulado (sin cámara).
- NPC Drawer: recheck visual ND3; mapa raster calibrado, área manual, trazado
  de rutas, reordenación, deshacer/rehacer, búsqueda, duplicados, guardado,
  población, horarios, simulación, zoom, paneles y exportación parcial.
- Entrada Qt nativa: se enviaron eventos de ratón y teclado de Qt a un botón,
  campo numérico y canvas; verificada una sola acción por pulsación.
- Workspace: fondo PNG real, paneles translúcidos, apertura del editor de
  personalización y persistencia del fondo en una configuración temporal.
- Comprobación de sintaxis y manifiestos de distribución.
- No se ejecutó Windows, PySide6, captura física, generación MPFB2 ni
  renderizado OpenGL nativo de Windows. Por ello se incluye el modo clásico.
  Tampoco se certificaron todos los flujos de cada estudio ni se midió el
  rendimiento del equipo del usuario.

Herramientas de desarrollo: qtui/smoke.py y qtui/check_controls.py.
