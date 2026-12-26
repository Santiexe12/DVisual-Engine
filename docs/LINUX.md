# D’Visual Studio en Linux
- Objetivo: Ubuntu 24.04 LTS y Linux Mint 22.x, 64 bits x86_64.
- Abre el paquete .deb con el gestor gráfico; autoriza dependencias de sistema del repositorio de tu distribución. Busca D’Visual Studio en el menú. En la primera apertura, la interfaz explica las descargas y permite cancelarlas antes de comenzar. No requiere Python global ni terminal.
- El paquete instala el código en /opt/dvisual-studio. El entorno privado (CPython, Qt/Tk, FFmpeg, PyTorch, etc.) se descarga de sus proveedores y se prepara bajo `$XDG_DATA_HOME/DVisualDesktop/online` (por defecto ~/.local/share). Ninguna biblioteca se obtiene del repositorio DVisual. Aproximadamente 573 MB de descargas (más dependencias del sistema) y 3 GB libres recomendados. Posteriores arranques no descargan de nuevo.
- Datos, proyectos y logs siguen en la ruta de usuario. Al reparar se prepara un entorno nuevo y se conserva respaldo del anterior. El gestor de paquetes desinstala el código del sistema, pero no borra los archivos del usuario ni el entorno privado; puedes retirar manualmente los entornos antiguos desde el explorador de archivos después de guardar los proyectos.
- El acceso de diagnóstico permite comprobar el entorno. La acción Modo clásico abre recuperación. Fallos del primer arranque: registro setup.log en la carpeta online.
- Blender, Godot, hardware y pesos de IA son opcionales; no se certifica ejecutar todos los motores en 4 GB.
- Ver desarrollo y pruebas: [DEVELOPMENT.md](DEVELOPMENT.md). El instalador pequeño no está firmado ni habilita la redistribución offline.
