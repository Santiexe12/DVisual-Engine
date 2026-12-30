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


## D’Visual Guide · 31.3 (actualización interna)

Desde Motion Studio o Face Map, pulsa **Guía visual** con el seguimiento detenido.
La primera vez descarga los vídeos desde la rama interna (~8,3 MiB); los archivos se
verifican con SHA-256 y se conservan en los datos locales del usuario. No se necesita
seleccionar ni importar archivos. Elige una demostración y su idioma. Face Map
preselecciona la pose que se está consultando. La guía funciona sin conexión tras
la descarga y no inicia la cámara ni modifica los datos de captura. Si Qt Multimedia
no está disponible, se abre el MP4 local en el reproductor del sistema.

El catálogo conserva el formato compatible con 31.1/31.2: solo código y JSON.
Los medios se distribuyen separadamente en `guide-media/31.3/`. El índice del
paquete registra sus partes, los tamaños y las huellas de los 64 MP4.
Las 32 demostraciones originales conservan su imagen y narración inglesa. Las
32 españolas usan los siete MP3 del propietario, alineados con el guion por
pausas y similitud acústica. No hubo validación auditiva humana de la pronunciación.
Se conserva la atribución y las licencias en el paquete; la licencia del proveedor
de los MP3 nuevos no fue identificada y debe confirmarse antes de una release pública.
