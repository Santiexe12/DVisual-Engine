# Actualizaciones internas de D’Visual Engine

La Beta pública 0.31.0 inicia el canal interno en **31.1**. La versión interna aparece al pie de **Ajustes**. Las actualizaciones de este canal se publican como cambios en la rama de GitHub y su manifiesto. Las etiquetas y las Releases quedan reservadas para entregas públicas mayores.

## Desde D’Visual

Abre **Ajustes → Buscar actualización**. Cierra los estudios y guarda tus proyectos antes de confirmar. D’Visual consulta el manifiesto del repositorio, compara las huellas de los archivos incluidos y descarga los que falten o sean distintos. Puedes repetir la comprobación en la misma versión para recuperar un archivo perdido. Si se actualiza la copia, abre D’Visual de nuevo al terminar.

Las primeras copias de Beta 0.31.0 incorporan el botón al aplicar el ZIP inicial. Si tu copia tiene inventario de integridad y aplicaste el ZIP manualmente, usa después **Buscar actualización** para sincronizar el inventario. El instalador de Windows se distribuye aparte y su registro en Windows depende del Setup que hayas usado.

Los archivos se bajan por HTTPS desde la rama del repositorio y se comprueban contra el SHA-256 y tamaño del manifiesto. El manifiesto se confía a ese mismo repositorio. El canal instala cambios de código y recursos JSON de la suite. Los proyectos, presets personales, entornos privados y ejecutables quedan fuera. Los archivos originales sustituidos en la última operación quedan bajo `.dvisual-update/previous/backup` en la carpeta de la aplicación. D’Visual intenta restaurar los archivos anteriores si la aplicación de un cambio falla. Una transacción pendiente se recupera al abrir el Workspace.

## Publicar una actualización interna

1. Cambia `DVisualStudio_PORTABLE/desktop/internal-version.json` cuando corresponda y prepara los cambios de código.
2. Desde la raíz del repositorio ejecuta `python desktop_sources/build_internal_catalog.py` y revisa `internal-updates.json`. Se genera desde la Beta pública 0.31.0.
3. Ejecuta `python desktop_sources/test_internal_update.py`. Incluye en el mismo commit código, versión y manifiesto. Mantén el endpoint de la rama que usa `desktop/internal_update.py`.

El alcance actual comprende archivos Python y JSON en rutas de aplicación admitidas. Las eliminaciones de archivos y los cambios de empaquetado o dependencias requieren una entrega compatible aparte.


## D’Visual Guide · 31.3.1 provisional

En **Principiante**, Motion Studio y Face Map muestran automáticamente un
panel compacto de 16:9 junto a la captura. En Profesional queda oculto al
entrar y se abre con **Guía visual**. La guía sigue la pose seleccionada,
los avisos de encuadre y calidad tras comprobar una foto, el pintado y las
etapas de movimiento; cada demostración se reproduce una sola vez por
sesión de ventana. Puedes elegir un vídeo manualmente, volver a Auto,
pausar, repetir, silenciar u ocultar el panel.

El primer uso prepara automáticamente los 64 MP4 (paquete existente 31.3,
8,3 MiB) en un trabajador separado; se comprueba SHA-256 de cada parte y vídeo
y se reutiliza sin conexión. No se piden archivos ni se abre una ventana
externa. Si no hay conexión se permite reintentar sin bloquear la captura.
La descarga se cancela durante grabación o trabajos pesados y se reintenta
cuando el estado lo permite. El reproductor detiene la voz durante una toma
real y conserva la imagen. Ningún tutorial decide, valida o modifica una toma.

El decodificador reutiliza FFmpeg del runtime privado incluido en los
instaladores, con vídeo RGB a 320×180 / 12 fps y PCM16 mono a 24 kHz.
Los fotogramas se dibujan con Qt Essentials dentro de la misma ventana.
El audio usa WinMM (WaveOut ya usado por Voice Studio) en Windows y el
sistema de audio nativo PulseAudio/PipeWire o ALSA en Linux; si no existe un
dispositivo de sonido, se conserva la demostración visual con texto. No se
necesitan Qt Multimedia, ffplay, nuevos paquetes ni códecs del usuario.
En una copia de desarrollo sin runtime se admite FFmpeg local instalado.

El catálogo sigue siendo compatible con 31.1/31.2: solo código y JSON;
los medios permanecen en `guide-media/31.3/`. La imagen y las voces de
los MP4 no se sustituyeron en 31.3.1. Se mantiene la atribución de los
siete audios españoles del propietario y la licencia de su proveedor
de síntesis debe confirmarse antes de una release pública. No se modifican
main, los instaladores ni las Releases públicas.

## 31.3.3 · Remasterización HUD e interfaces

Actualización acumulativa del canal interno: controles, estados de selección,
foco y desactivación, contraste de los cinco temas, barras de acciones
desplazables, Workspace, Project Hub, Production, Motion (incluido Face Map),
Animation y NPC Drawer. Se conserva el reproductor integrado de D’Visual Guide
y las correcciones de estabilidad de 31.3.2. El apartado de Ajustes sigue
siendo el punto de descarga; la versión interna aparece también en el Workspace.

Validación: instalación de la actualización desde una copia de 31.3.2 con los
archivos del nuevo catálogo, comprobación de integridad y respaldo, pruebas de
interfaz Qt sin pantalla, temas, navegación, guía y cancelación. Las pruebas
en Windows con dispositivos de captura físicos siguen pendientes.

## 31.3.4 · Voice Studio: carga y recuperación del motor

El motor se inicia solo al pulsar Generar, Generar muestra de voz o Comprobar
equipo; no bloquea la entrada al editor con una precarga automática.
El supervisor limita el arranque del proceso a 20 s, la importación de
PyTorch a 60 s, las restantes fases de carga a 90 s por fase y la síntesis
sin nuevos fotogramas de audio a 60 s. La operación completa mantiene su
límite máximo existente. Los tiempos son límites de recuperación, no
estimaciones de duración: el motor puede tardar menos o requerir diagnóstico
si supera alguno. La interfaz muestra el temporizador de la fase.

Cancelar está disponible incluso en Rendimiento y diagnóstico. Durante
una carga nativa se detiene el proceso, y durante generación se intenta
cancelar de forma cooperativa con un plazo de 3 s antes de detenerlo.
Los WAV anteriores y los proyectos se conservan. Un bloqueo no deja el editor
ocupado y se puede reintentar. El comando Reiniciar motor libera su proceso
sin borrar modelos ni muestras. Abrir registro muestra el diagnóstico local
(actual y anterior en la carpeta Voice); los registros siguen siendo locales.
El entorno de Windows evita dependencias de Qt ajenas a Voice, y se verifica
la versión instalada antes de importar PyTorch. No cambia Pocket TTS, sus
pesos, las voces ni los instaladores.

Verificado con supervisión de subprocessos reales controlados que simulan
bloqueos, recuperación y cancelación, más Qt sin pantalla. El tiempo real
de inferencia con el modelo en Windows depende del equipo y queda pendiente.
