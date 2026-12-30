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
