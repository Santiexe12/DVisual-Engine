# Seguridad

## Informar una vulnerabilidad
Este paquete todavía no tiene un canal público. Comuníquelo en privado a quien se lo entregó; quien lo publique debe
añadir aquí su canal antes de hacerlo. No abra un informe público con el detalle de un fallo sin corregir.

## Qué protege
- ZIP: se validan todas las entradas antes de extraer (rutas, enlaces, archivos especiales, colisiones y tamaños).
- Modelos ajenos: se copian aislados; se rechazan enlaces remotos y rutas fuera de su carpeta, y no se cargan
  imágenes externas a la copia. No se ejecutan scripts de archivos `.blend` ni de paquetes.
- Sin telemetría ni envío de contenido. La red solo se usa en `setup` y `pack-install`, por orden del usuario.

## Qué no protege
No es un sandbox. Los importadores de Blender procesan archivos ajenos con los permisos del usuario: un fallo en
ellos queda fuera del alcance del núcleo. Para archivos de origen dudoso, use una cuenta o máquina aislada.
