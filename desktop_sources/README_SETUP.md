# Instaladores de D’Visual Engine
Windows: extraer juntos DVisualEngine_Setup.exe y la carpeta Installer_Files (incluye el payload, scripts y branding). Abrir el EXE desde Explorer, no desde el visor ZIP. Descarga inicialmente las dependencias de proveedores originales, verifica SHA-256 e instala el runtime privado. No necesita Python instalado ni comandos. El EXE no está firmado; la ejecución nativa del candidato debe verificarse.

Fuentes: setup_online.ps1 (motor y GUI), launch_setup.ps1 (verifica script), build_setup.py/make_exe.py (launcher PE), build_app_launchers.py (lanzadores propios), package_online_windows.py (build íntegro) y runtime_prepare.py (preparación compartida en el árbol de la suite). El icono original se reproduce desde branding/DVisual_Logo_Original.webp con generate_draft_icon.py; los temas usan generate_theme_art.py. Los antiguos scripts offline se mantienen como referencia privada de mantenimiento, no como vía de distribución pública.
Linux: package_online_linux.py y linux/online_start.sh; ver docs/LINUX.md.

## Idioma (desde Alpha 0.24)
El asistente online de Windows y la preparación inicial de Linux ofrecen Español / English; guardan la preferencia del usuario antes de iniciar el entorno privado. La interfaz y los avisos usan la preferencia, mientras los manifiestos, hash, eventos técnicos y rollback conservan sus contratos. La validación de Windows real sigue pendiente; véase docs/I18N.md.

## Desinstalar en Windows

El instalador online registra la copia para la cuenta actual. Abre **Configuración → Aplicaciones → Aplicaciones instaladas**, busca **DVisual Engine Beta 0.31.0** y elige **Desinstalar**. Cierra el programa y sus estudios antes de continuar. Cada instalación paralela tiene su propia entrada.

El desinstalador retira los archivos inventariados de esa copia y los accesos del Escritorio y de Inicio que todavía apuntan a ella. Conserva archivos añadidos por el usuario, proyectos, preferencias, respaldos y entornos compartidos. Si quedan archivos personales dentro de la carpeta de instalación, esa carpeta se conserva.

Las copias portables y las instaladas con un Setup anterior requieren ejecutar el Setup actualizado para obtener una entrada. El instalador informa si Windows rechaza el registro.
