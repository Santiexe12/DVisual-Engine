# Production Studio · integración de la Beta

La rama de integración contiene Engine Connect y Production Studio. Los instaladores públicos continúan en 0.27. Abre Inicio → Gestionar (Ctrl+P). Para practicar, crea una copia independiente en Plantilla → Pulso.

## Comparar y aprender

En Recursos selecciona una o dos revisiones de geometría estática GLB, glTF u OBJ. Comparar 3D muestra ambas en ventanas de igual tamaño con rotación y zoom sincronizados. La escala se ajusta por modelo. Los contadores indican triángulos originales, tamaño con dependencias y muestra dibujada. La vista simplificada no representa materiales, pieles ni iluminación final. Usa Aprender para probar una comparación, comprobar un lote o preparar una transferencia hacia Animation.

Los límites del visor son 64 MiB de entrada, 128 MiB de presupuesto estimado del importador por modelo y hasta 7.000 triángulos dibujados por vista. Ahorro reduce la muestra a 2.500. Son límites locales del visor. No se ha medido el consumo total en un equipo de 4 GB.

## Automatizar

Selecciona recursos y pulsa Automatizar. Configura el destino, formatos permitidos y tamaño combinado. Deja ambas casillas desmarcadas para verificar dependencias, revisiones y compatibilidad sin generar archivos. Para publicar elige una carpeta nueva. El informe opcional se escribe fuera del paquete con sufijo -QA.json. Con solo informe selecciona un archivo nuevo. La cancelación conserva cualquier paquete cuya publicación ya haya finalizado.

Cada usuario puede guardar hasta 32 perfiles. Importar JSON carga los campos para revisión y Exportar JSON guarda una copia nueva. El contrato de extensión es declarativo y de orden fijo. No se cargan módulos de terceros ni comandos incluidos en perfiles.

```json
{"name":"Godot models","target":"Godot","formats":["glb","gltf"],"max_mib":128,"report":true,"export":false}
```

Revisiones muestra el historial del recurso seleccionado. Recuperar crea una copia verificada en una carpeta nueva si la revisión y sus dependencias aún existen. Para archivos originales sobrescritos se requiere una copia de seguridad. Diagnóstico comprueba el catálogo y permite abrir la herramienta de diagnóstico del escritorio.

## Capturas locales

En Qt usa F8 para guardar un PNG y F9 para iniciar y detener una grabación de la ventana. Se requiere FFmpeg con soporte MPEG-4 en PATH para MP4. No se descarga automáticamente. La grabación es silenciosa, hasta 1280 × 720, 10 fotogramas por segundo y 600 cuadros. Bajo carga puede omitir cuadros y acortar la reproducción. Detén la grabación antes de cerrar la ventana. Revisa que rutas y nombres visibles se puedan compartir.

## Verification

From DVisualStudio_PORTABLE run python workspace/tests/check_workflow_027.py with Godot 4 on PATH for the editor import and scene checks. Run python workspace/tests/check_production_029.py with Qt and FFmpeg for the batch, restore, profile, PNG and MP4 checks. Run python edie/check.py for the EDIE catalog interface. qtui/hud_test.py takes one studio identifier per invocation.

The nine studio smoke tests use offscreen Qt and sample data. Camera capture, real voice inference, full Blender processing, native installers and physical 4 GB hardware are outside these checks. The 20 EDIE entries receive structural checks. The suite does not execute all 20 user operations.
