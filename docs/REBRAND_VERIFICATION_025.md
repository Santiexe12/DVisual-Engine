# Alpha 0.25 — verificación de identidad

Fecha: 2026-12-26. Base: archivo fuente Alpha 0.24 de la biblioteca del titular. El commit remoto informado no pudo comprobarse desde este entorno; el historial remoto no se modificó. Los resultados siguientes son locales y no sustituyen instalación nativa.

| Prueba | Resultado |
|---|---|
| Sintaxis Python | PASS — 478 archivos analizados |
| Internacionalización, persistencia, guías, búsqueda, catálogo, hash Setup | PASS — 5 pruebas, la prueba Qt se ejecutó separada |
| Qt con PySide2/Qt5 offscreen Linux | PASS — título D’Visual Engine y Alpha 0.25 en EN/ES, cambio de idioma, nombre de aplicación y desktop identity constantes; 1 prueba Qt, 5 de núcleo omitidas deliberadamente en esta ejecución |
| Locks de dependencias | PASS — 3 comprobaciones, plataformas Windows/Linux, rechazo de caché corrupta y nombres inseguros |
| Shell y C Linux | PASS — sh -n, gcc C11 con avisos como errores |
| Windows Scripts PowerShell | PASS — PowerShell 7.4.13 bajo Linux, parser y ScriptBlock.Create para setup offline y online, worker y wrapper; no ejecución Windows/WinForms |
| Windows lanzador nativo de instalación | PASS — 7 escenarios del arnés x64 de API simuladas en Linux; no es una prueba de Windows |
| Build candidato Windows x64 online | PASS — 965 archivos del payload, SHA-256 externo e interno comprobado, catálogo coincide, identidad UTF-16LE presente en los 3 lanzadores propios |
| Build candidato Linux .deb online | PASS — 941 archivos de app, SHA-256 comprobado, paquete dvisual-studio, versión 0.25~alpha2, desktop entry y catálogo verificados |
| Archivos de licencia, avisos, atribuciones, recursos, lock y módulos | Conservados; comparación contra ZIP base, sin borrados |
| Distribución | ZIP de fuentes, no contiene instaladores candidatos ni dependencias redistribuidas |

La preparación Windows nativa, barra de tareas/anclaje, reparación y accesos directos COM, instalación en Cinnamon/GNOME, entorno fijado PySide6, equipos físicos de 4 GB, captura y audio no están certificados. No se publicaron binarios. No se ha cambiado el historial remoto ni sus etiquetas; véase la guía de actualización.

Los informes anteriores, en especial I18N_VERIFICATION.md y SOURCE_SHA256_024.txt, documentan Alpha 0.24 y no son resultados de 0.25.
