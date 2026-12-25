# D'Visual Motion — interfaz inicial
Windows: instalar Python 3.11 de 64 bits, extraer el ZIP, ejecutar instalar_windows.bat y luego abrir_motion.bat.
La instalación descarga dependencias y modelos; el uso posterior es local. Blender es opcional para captura y necesario para FBX/GLB.
Si ya instalaste el núcleo, abre dvisual_motion.py con su Python.
Flujo: Capturar (detectar cámaras o importar vídeos), Procesar, Revisar (cargar esqueleto), Exportar.
Sin patrón/calibración válida la profundidad es estimada. La vista es una proyección del esqueleto, no un render de personaje.
Para sincronizar vídeos, marca el mismo evento en ambas cámaras o indica un desfase.
La interfaz conserva los registros de caché del pipeline y sustituye sus opciones recordadas por las de la interfaz.
Los clips se guardan mediante la API; la exportación incluye los clips definidos en la sesión.
Prueba realizada: arranque de las cuatro pestañas y creación de sesión real del núcleo bajo pantalla virtual Linux. No se verificaron cámaras físicas, instalación Windows, MediaPipe ni exportación Blender en este entorno.
Se conserva el núcleo original y su manifiesto original; los archivos de interfaz son añadidos. Revisar licencias antes de publicación pública.
