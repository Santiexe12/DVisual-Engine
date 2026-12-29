# Engine Connect · 0.28 · integrado en Beta 0.30

Pulsa Ctrl+P y elige Instalar plugin Godot en una copia de un proyecto de confianza. Activa D’Visual en Proyecto → Ajustes del proyecto → Plugins. La instalación crea addons/dvisual y conserva cualquier instalación existente.

1. Exporta recursos con Ctrl+E a una carpeta nueva fuera del juego. Revisa el contenido y copia el paquete entero en una subcarpeta nueva de res://. No ejecutes scripts de procedencia desconocida. Las huellas detectan cambios y no certifican la autoría.
2. Abre DVisual.tscn en Godot para recorrer la vista 3D. En otra escena 3D usa Proyecto → Herramientas → D’Visual → Godot. Elige el archivo, revisa el recuento y confirma. Repite con otra carpeta para actualizar DVisualLink. Conserva la transformación del conjunto. Deshacer recupera la instancia anterior. Guarda tus cambios locales antes de sustituirla.
3. Para volver a D’Visual abre una escena 3D de confianza y elige Godot → D’Visual (GLB). Guarda con nombre nuevo e importa el GLB con Ctrl+I. La conversión no transporta lógica de juego.
4. Los paquetes neutrales de NPC generan patrullas lineales, esperas y horarios semanales sin condiciones. Cada marcador admite un modelo, clips walk e idle, texto y audio. Llama a interact() para iniciar el diálogo. Ajusta seconds, day y clock_rate desde el juego. Las patrullas vuelven al origen al terminar. No hay resolución de obstáculos, sincronización de combate ni diálogo ramificado.
5. connect.exchange entrega metadatos y huellas para futuros adaptadores Unity y Unreal. Esos editores aún no tienen plugin.

Godot 4.8 headless · la prueba workspace/tests/check_workflow_027.py comprueba importación, movimiento, pausa de horario, diálogo y detección de cambios. La interacción manual con los menús del editor y el ajuste de animaciones sobre rigs externos requieren validación adicional.
