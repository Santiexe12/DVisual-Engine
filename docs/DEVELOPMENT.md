# Desarrollo y verificación
Un solo árbol DVisualStudio_PORTABLE para Windows y Linux. Mantener contratos de estudio, aislamiento de motores y formatos. El árbol propio se publica bajo GPL-3.0-or-later; componentes de terceros mantienen sus licencias. No añadir activos privados o bibliotecas empaquetadas sin revisión.

## Build de los instaladores en línea (desarrolladores)
- Windows x64: Python 3.11+ de desarrollo, GNU as/objcopy/nm en Linux x64 y PowerShell para comprobar sintaxis. `python desktop_sources/package_online_windows.py SALIDA.zip`. Compila los lanzadores propios y verifica las capas de script, crea payload y cadena de SHA-256. No necesita un runtime Windows para construir; sí Windows real para ensayar la instalación.
- Linux x64: Python 3.11+, GCC y dpkg-deb. `python desktop_sources/package_online_linux.py STAGING SALIDA.deb` (rutas nuevas). No incluye Python ni bibliotecas de terceros. El launcher ELF se compila desde desktop_sources/linux/launcher.c y el instalador gráfico obtiene el runtime de los proveedores.
- Núcleo común de preparación: DVisualStudio_PORTABLE/desktop/runtime_prepare.py; locks de plataforma desktop/online-windows.json y online-linux.json. Probar descargas, hashes, reintentos, fallo/rollback, arranque y los estudios. No editar hashes para aceptar versiones no verificadas. Los proveedores pueden retirar una build; ese caso debe fallar de forma segura y requiere nuevo lock/release.
- Los antiguos package_windows.py y package_linux.py se conservan para mantenimiento/entornos privados. Requieren inputs históricos y no son el mecanismo de distribución pública; no se les ha autorizado redistribuir el runtime offline. No usar la versión de source sin los manifiestos originales para reconstruir un offline.

## Pruebas
El diagnóstico integrado (release_check.py) ejecuta subprocesos aislados y guarda informes JSON. Los fixtures deben ser sintéticos o atribuidos. Pruebas físicas y motores externos se registran como omitidos cuando no están disponibles. No usar Python global ni comandos en el flujo del usuario final.

## Internacionalización (Alpha 0.24)
El catálogo está en DVisualStudio_PORTABLE/dvisual_i18n/catalog.json. Consulta [I18N](I18N.md) para contratos, prueba rápida y límites. No conviertas identificadores ni datos de proyectos en claves de texto localizado.
