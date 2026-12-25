# Verificación — Alpha 0.22.3
Fecha: 25 de diciembre de 2026. Entorno de construcción Linux con PowerShell, no Windows.

- Limpieza: 84 archivos de entrega histórica, bookmarks y registros omitidos; copia original conservada. 522 archivos de código y lanzadores (.py, .gd, .ps1, .bat, .exe) de la aplicación coinciden por SHA-256 con la base. 462 archivos Python de la aplicación compilados sintácticamente.
- Instalador gráfico: scripts PowerShell y scriptblocks analizados sin errores; nuevo EXE generado; cadena SHA-256 EXE → launcher → setup → payload comprobada.
- Instalación: ejecución real del worker en directorio de prueba aislado de Linux, finalizada con 1.057 entradas del manifiesto verificadas; extracción y verificación de 27.727 archivos de runtime correctas. No se ejecutaron los componentes Windows nativos.
- Reempaquetado: package_windows.py ejecutado con el runtime incluido, manifiesto de contenido idéntico al candidato.
- Git: reglas comprobadas en un repositorio temporal; instalador, binarios, logs, EDIE y recursos pendientes excluidos. No se ha publicado nada.
- Pendiente: prueba gráfica, cierre y anclaje en Windows real, pruebas con hardware y motores externos, autorización de licencias y redistribución. No es certificación de estabilidad ni de permisos.
