# Instalador de Windows
En la distribución de Windows, extrae juntos DVisualStudio_Setup.exe, DVisualStudio_payload.zip y desktop_sources. Ejecuta Setup desde el Explorador. No requiere Python global. Los scripts verifican hashes, extraen a una ubicación temporal y realizan una prueba de arranque antes de reemplazar la instalación.
Para construir: ejecutar build_setup.py con Python de desarrollo y PowerShell, después de preparar el payload y actualizar los hashes de setup.ps1 y launch_setup.ps1. Los ejecutables no están firmados.
