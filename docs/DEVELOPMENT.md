# Desarrollo y verificación
Esta distribución local contiene código y el instalador. Usa los recursos locales íntegros y autorizados. Mantén una rama privada hasta resolver licencias.

- Usar la arquitectura Windows x64 y runtime fijado en BUNDLE 0.22.3. Para desarrollo usar entorno aislado, no cambiar Python global ni mezclar paquetes históricos con los fijados para standalone.
- Revisa `desktop_sources/README_SETUP.md`, `build_setup.py`, `make_exe.py`, `setup.ps1`, scripts de validación y `DVisualStudio_PORTABLE/release_check.py` del árbol real. Ejecutar la secuencia de build descrita por esas fuentes, no asumir que el kit trae compilador/archivos requeridos. Registrar toolchain, comandos, versiones y fuentes exactas.
- Mantener fixtures autorizados, no subir datasets privados. Pruebas por núcleo, GUI/Qt/Tk, estudio, contratos de proyecto, recuperación y exportaciones. Para pruebas con cámaras, Blender/Godot y Windows real registrar lo omitido y causa.
- Mantener seguridad de staging: no modificar proyectos reales, directorios de instalación anteriores ni registro/anclajes sin consentimiento. Probar cambios en perfiles aislados.
- Revisar regresiones de los nueve estudios y licencias cuando se cambien locks. Documentar los resultados en un informe de release; no atribuir pruebas históricas al candidato nuevo.

Para volver a empaquetar sin descargar el runtime, utiliza desktop_sources/package_windows.py con el payload existente y una ruta de salida nueva. Requiere Python de desarrollo y PowerShell. No reconstruye el runtime ni los lanzadores de la aplicación; deben existir sus versiones locales verificadas. No certifica un build reproducible desde fuentes de las dependencias.
