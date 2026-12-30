# Motion Studio unificado — actualización de Beta 0.31.0

Base: commit `270135aa0721fe378fa01e8b7ad36ef5834ae93c` de
`feature/face-map-performance-capture`. GPL-3.0-or-later. El cambio conserva
los estudios clásicos, las preferencias previas, las licencias, el instalador,
el icono y las publicaciones existentes.

## Uso (sin terminal)

1. Abre Motion Studio desde Inicio. **Probar ejemplo** funciona sin webcam ni
   detectores. El maniquí usa la malla articulada generada por el exportador existente.
2. Activa la cámara; la descarga de detectores oficiales se autoriza una vez
   cuando falta alguno. La cámara y los modelos se cierran al detener el seguimiento.
3. Verifica los indicadores de cuerpo, rostro y manos. Pulsa **Grabar** cuando
   estés listo, **Pausar** para excluir una sección y **Detener** para guardar.
4. Selecciona una toma del desplegable, arrastra la línea temporal, y marca inicio
   y fin para recortar una copia. Duplicar y ajustar una expresión en modo
   Profesional también crean tomas nuevas.
5. Carga o arrastra un personaje local. El maniquí sigue siendo una opción.
   Exporta GLB (recomendado), glTF, FBX o BVH según el destino seleccionado.
   Abrir archivo solo se habilita después de una exportación existente.
6. Para vídeo, elige el archivo una sola vez. No hay archivos de tracking ni
   de rig que localizar manualmente.

El modo Profesional añade opciones de detalle, desactivación de cara/manos,
FPS, p95, RSS y muestras omitidas; Face Map (3/6/20 referencias, guardado de
geometría con consentimiento, sin fotos por defecto), ajuste de expresión,
multicámara clásico y edición corporal en Animation. La acción **Editar
animación** abre un proyecto Animation derivado automáticamente de la toma; el
editor clásico conserva su propio historial. El original y sus canales
faciales quedan intactos. Face Map puede abrir el proyecto de referencias
generado dentro de Motion para correcciones y fitting opcional.

## Contratos de almacenamiento y compatibilidad

- Proyecto privado: `~/DVisual/Mocap/MotionStudio/project.json`. Cada toma
  tiene ID, manifiesto, origen, timestamp, avatar opcional, duración y estado.
- Cada 48 muestras se escribe un checkpoint numérico atómico. Al finalizar,
  se valida la toma canónica, se publica el manifiesto y solo entonces se
  eliminan checkpoints de esa toma. Una toma interrumpida puede recuperar los
  bloques ya guardados. No se escribe RGB ni audio continuo. Las referencias
  geométricas de Face Map requieren consentimiento y se guardan separadamente.
- Único worker de captura; el último frame reemplaza el anterior en la
  vista previa. Reloj monotónico de cámara, PTS de vídeo con fallback índice/FPS,
  conversiones BGR/BGRA/gris, muestreo limitado y cierre tras fallos consecutivos.
  Tiempo máximo 5 min/4800 muestras por toma, no duración total de la sesión.
- GLB/glTF/VRM compatible: malla CPU skinned, material de color plano, morphs
  con nombres y binds básicos VRM 0/1; límite 100k vértices/12k triángulos.
  Mallas comprimidas, sparse accessors, rigs con shear/reflejos y geometrías
  fuera de presupuesto no tienen vista de malla. Se identifica respaldo óseo.
  Los exportadores conservan recursos admitidos; no se promete MToon,
  reconstrucción facial exacta, depth monocular preciso ni FBX universal.
- FBX/binario compatible y BVH: salida de movimiento óseo; FBX destino conserva
  recursos según las capacidades del escritor existente. La vista FBX es ósea.
- Camera discovery usa el enumerador existente; cuando no hay nombre disponible
  ofrece el índice de dispositivo. Se prueban los backends existentes acotados.
- No hay un instalador nuevo ni cambios de versiones, dependencias obligatorias
  o modelos incorporados al repositorio. Los scripts de empaquetado ya copian
  el árbol portable y sus nuevos módulos. El ZIP de esta tarea es un overlay
  de fuente para la rama indicada, no un instalador firmado; no reemplazar
  manualmente archivos de una instalación cuyo manifiesto está firmado.

## Verificación dirigida, 29-12-2026

- `tests/unified_motion_checks.py`: captura con detectores simulados, pausa,
  desconexión con guardado, reapertura, recorte, recuperación de checkpoint,
  decodificación de AVI sintético con OpenCV, deformación real de malla,
  cuatro exportadores; ventana Qt real en offscreen, ejemplo sin red,
  duplicación y render de widget.
- Blender independiente: importación GLB y glTF con armature de 61 huesos,
  geometría y acciones válidas. FBX/BVH: un armature de 61 huesos y acción;
  sin malla en salida de esqueleto predeterminado. La animación de ejemplo
  no se incrusta en el maniquí neutral de caché v2.
- Pruebas puntuales posteriores: detector opcional sin modelos, binds de
  morph VRM 0/1, creación automática de proyecto Animation y apertura del
  módulo Face Map en el mismo proceso Qt. No se han repetido baterías globales.
- Entorno: Linux, Python 3.12.16, PySide6 Essentials 6.8.3, OpenCV headless 5.1.0.95.
  Pendiente: webcam física en Windows y Linux, MediaPipe con modelos y
  rendimiento real de un equipo de 4 GB, instalación limpia/actualización
  nativa, validación visual de rigs VRM/FBX externos complejos, prueba
  de fotos biométricas con consentimiento. No se certifica Beta distribuible
  hasta cerrar estas pruebas. Los diagnósticos muestran métricas observadas,
  no garantías de FPS. El mapeo manual avanzado/MPFB2 y calibración multicámara
  siguen en sus editores especializados; no son requisitos de captura básica.
