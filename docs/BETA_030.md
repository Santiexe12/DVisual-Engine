# D’Visual Engine · Beta 0.30

Esta versión preliminar reúne las dos entregas internas. Si vienes de la Alpha 0.27, guarda los proyectos y cierra los estudios antes de instalar. Ambos instaladores preparan dependencias por Internet. El ejecutable de Windows no está firmado.

## Primer recorrido

1. Abre Gestionar con Ctrl+P y crea la plantilla Pulso en una carpeta de pruebas.
2. Pulsa Aprender y compara dos modelos. Arrastra para girarlos y usa la rueda para acercar.
3. Prueba Automatizar sin marcar las casillas de salida. Revisa la compatibilidad y el tamaño antes de crear una copia.
4. Exporta con Ctrl+E. Lee [Engine Connect](ENGINE_CONNECT.md) para instalar el complemento en una copia de un proyecto de confianza. Los paquetes con patrullas incluyen código GDScript. Revisa el contenido antes de abrirlo en Godot.
5. En Qt puedes capturar la ventana con F8 o grabarla con F9. Usa F9 de nuevo para terminar. El vídeo es silencioso y requiere FFmpeg en PATH. El límite es 600 fotogramas a 10 fps. Consulta [Production Studio](PRODUCTION_STUDIO.md) para ver formatos y límites.

## Verificación y alcance

- Godot 4.8 en modo headless importó la escena de prueba. Se verificaron la transferencia a Animation, las rutas, el movimiento, el diálogo y la pausa y reanudación de una patrulla al cambiar de día.
- Se probaron el gestor de proyectos, los perfiles, la restauración de revisiones disponibles, la detección de cambios, el visor Qt, una captura PNG y la lectura de una grabación MP4. La prueba de producción se ejecutó también desde el paquete DEB extraído.
- El instalador Windows superó la validación de sintaxis de PowerShell. Los paquetes se distribuyen como candidatos de prueba. Faltan instalación y actualización nativas de escritorio, mediciones físicas con 4 GB, cámara, voz y pruebas manuales del complemento en proyectos externos.
- Se revisó la estructura del catálogo de 20 herramientas de D’evil. Las pruebas funcionales en EDIE cubrieron recursos, audio, frases, filtros, exportación y reapertura. Quedan operaciones individuales por probar.
- Las rutas son lineales. Las patrullas semanales no resuelven obstáculos ni diálogos ramificados. Unity y Unreal disponen de perfiles de intercambio, sin complementos nativos.

## English

Beta 0.30 combines Engine Connect and Production Studio. Open Manage with Ctrl+P, create a Pulso template, and use Learn to compare models. Try Automate with both outputs disabled before exporting with Ctrl+E. Review generated scripts before opening a Godot package in a trusted project copy. Qt supports F8 screenshots and F9 silent MP4 recording with FFmpeg on PATH.

We tested headless Godot 4.8 scene loading, NPC schedules across midnight, dialogue, resource transfers, recovery, Qt previews, profile validation, PNG capture and MP4 decoding. The extracted Debian package passed production checks. Windows setup scripts passed PowerShell parsing. Both installers need internet for initial setup. Windows binaries are unsigned. Native desktop installs, physical 4 GB machines, camera and voice devices, and manual editor integration still require validation.
