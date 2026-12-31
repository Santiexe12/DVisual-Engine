# D’Visual Engine — QA interno 31.3.2

Base: `66be611f93dfc830f549af4d05fa80d0cbea333a`, rama `feature/face-map-performance-capture`. No se modifica main, los lanzamientos públicos, los assets 3D ni el material audiovisual.

## Correcciones

- **Interfaz Qt/Tk:** el vaciado de geometría y repintado ya no despacha temporizadores, entradas de usuario ni eliminaciones diferidas dentro de una reconstrucción. Protección contra vaciados reentrantes, temporizadores sobre widgets destruidos y esperas de ventanas ya cerradas. Se evita reasignar estilos y fuentes idénticos. El atajo de captura admite la ubicación de QShortcut en ambos bindings compatibles.
- **Arranque:** comprobación de intérpretes cancelable, límite de 45 s por candidato y presupuesto total de 90 s para el recorrido interactivo. Cancelar termina el proceso de comprobación y no abre el editor. Las instalaciones de dependencias tienen un límite por subproceso; no se interrumpen durante escrituras/transferencias de proyectos.
- **Actualización interna:** descarga fragmentada con límite de tiempo, cancelación antes del commit de archivos; una vez iniciado el reemplazo se conserva la transacción de respaldo y recuperación. Los controles vuelven a estar disponibles tras finalizar o cancelar.
- **Face Map:** detención de cámara sin espera en el hilo de interfaz; se impide reabrirla mientras el controlador anterior siga liberándose. Los fallos de importación/inicialización de cámara se informan por la cola de estado. No se alteran evaluaciones ni parámetros de aceptación de captura.
- **Guía audiovisual:** recuperación de caché dañada, espera cancelable por otro Studio, descargas en bloques con límites, y exclusión de reproducciones de audio simultáneas al alternar rápidamente pausa y reproducción.
- **Herramientas de instalación:** sincronización del hash del script PowerShell en la plantilla fuente. Los empaquetadores siguen recalculándolo para su propio payload. No se reconstruyeron ni sustituyeron los instaladores públicos.
- Se actualizaron pruebas históricas del catálogo de estudios y PYTHONPATH a la estructura vigente, sin omitir sus comprobaciones de integridad.

## Evidencia del beta test

Pruebas ejecutadas sobre una copia restaurada del árbol remoto, con datos sintéticos y directorios de usuario temporales. Linux, Python 3.12 para pruebas de núcleo y Python 3.13 + Qt5/PyQt5 como puente de compatibilidad offscreen para pruebas visuales. No se confunde esta última con certificación nativa de PySide6.

- 519 archivos Python compilados sin SyntaxError.
- 24 de 26 suites existentes finalizaron satisfactoriamente, con algunas pruebas omitidas según sus requisitos; dos no pudieron ejecutarse completamente: Face Paint necesita OpenCV y la suite facial necesita pytest. Los errores iniciales por fixtures ausentes se resolvieron restaurando los blobs exactos; las aserciones de catálogo y de rutas antiguas fueron actualizadas.
- 8 regresiones nuevas aprobadas: reparación/contención/cancelación/integridad de guía, cancelación transaccional de actualización, cierre no bloqueante de la cámara simulada, exclusión de audio y comprobación de procesos con cancelación y límite.
- HUD y los nueve estudios abrieron en Qt offscreen: Asset, Folder Optimizer, NPC Drawer, Optimization, Motion, Animation, Facial, Character, Voice. También se abrieron Motion Quick y Face Map (presentación sin captura física).
- Ciclo de vida de las 10 guías textuales, interfaz de Asset, dashboard fluido, ocho selecciones consecutivas Principiante/Profesional, espera de ventanas cerradas y cancelación del actualizador desde su botón: comprobados.
- Paquete real de 64 MP4 instalado localmente con comprobación de hashes. 64/64 decodificados de principio a fin con vídeo y audio; además, cuatro extremos de duración ES/EN pasaron por el decodificador del Studio.
- Catálogo interno acumulativo validado contra los archivos locales; pruebas de reparación, respaldo, integridad y rollback aprobadas.

## Pendiente de validación en equipo real

Windows y Linux con el runtime empaquetado PySide6, instalación completa, cámara/MediaPipe/OpenCV, reproducción audible por dispositivo, GPU/visor 3D y estabilidad durante una sesión prolongada. La prueba de cierre con cámara simulada no permite prometer que todos los drivers físicos responderán; el hilo de interfaz ya no espera a su liberación. No se certifica la beta como libre de errores ni se hacen pruebas de rendimiento no representativas del PC del usuario.

## Instalación

Abre D’Visual → Ajustes → Buscar actualización; cierra otros estudios antes de confirmar. Tras aplicar, vuelve a abrir el Studio y verifica la versión interna 31.3.2. El actualizador conserva respaldo y no modifica los proyectos personales.
