# Instaladores de D’Visual Engine
Windows: extraer juntos DVisualEngine_Setup.exe y la carpeta Installer_Files (incluye el payload, scripts y branding). Abrir el EXE desde Explorer, no desde el visor ZIP. Descarga inicialmente las dependencias de proveedores originales, verifica SHA-256 e instala el runtime privado. No necesita Python instalado ni comandos. El EXE no está firmado; la ejecución nativa del candidato debe verificarse.

Fuentes: setup_online.ps1 (motor y GUI), launch_setup.ps1 (verifica script), build_setup.py/make_exe.py (launcher PE), build_app_launchers.py (lanzadores propios), package_online_windows.py (build íntegro) y runtime_prepare.py (preparación compartida en el árbol de la suite). El icono original restaurado se reproduce desde branding/DVisual_Logo_Original.webp con generate_draft_icon.py; los temas usan generate_theme_art.py. Los antiguos scripts offline se mantienen como referencia privada de mantenimiento, no como vía de distribución pública.
Linux: package_online_linux.py y linux/online_start.sh; ver docs/LINUX.md.

## Idioma (desde Alpha 0.24)
El asistente online de Windows y la preparación inicial de Linux ofrecen Español / English; guardan la preferencia del usuario antes de iniciar el entorno privado. La interfaz y los avisos usan la preferencia, mientras los manifiestos, hash, eventos técnicos y rollback conservan sus contratos. La validación de Windows real sigue pendiente; véase docs/I18N.md.
