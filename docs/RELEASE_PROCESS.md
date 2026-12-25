# Procedimiento de release (borrador, no ejecutar aún)
## 1. Cierre de fuente
Autorización del titular por escrito, revisión de todos los bloqueantes, LICENSE real, preservación avisos, revisión sensible de archivos/tracked history, arte y modelos. Congelar fuente correspondiente exacta, commit, build scripts, cambios y toolchain. Comprobar que el alcance aprobado aún arranca todos los estudios prometidos y no contiene recursos ajenos.

## 2. Build y pruebas obligatorias
Sobre copia limpia, generar instalador, payload y manifiestos desde fuente autorizada, sin runtime global. Candidato Windows x64 probado en Windows real (cuenta sin privilegios cuando proceda): instalación nueva, actualización/rollback, reparación, acceso directo, icono/nombre en Explorer y barra de tareas, cierre normal y error 7, Qt/Tk, multimedia, nueve estudios, export con motores cuando aplique, modelos opcionales/cámaras y límites de memoria. Registrar sistema, casos aprobados/fallidos/omitidos y evidencia. Si falla un requisito, no publicar. No afirmar firma digital si no existe; si no va firmado, avisar claramente y declarar decisión del titular.

## 3. Artefactos propuestos
- ZIP Windows x64 completo con Setup y payload, manifiesto íntegro y licencias/avisos actualizados. No ponerlo en Git.
- Source archive del tag y archivo separado de **Corresponding Source** si el material requerido no está completo en el tag (código/patches/build scripts, bibliotecas copyleft, fuentes exactas y mecanismo de obtención).
- SHA256SUMS.txt de los artefactos finales, SBOM SPDX actualizado al build real y THIRD_PARTY_NOTICES/licencias aplicables incluidos dentro del instalador y/o distribución según obligaciones.
- Release notes con cambios, instrucciones Windows, requisitos reales, limitaciones y canales de reporte.

Calcular SHA-256 en PowerShell: `Get-FileHash -Algorithm SHA256 .\ARCHIVO_REAL.zip` y registrar resultado. La huella de referencia en el kit no vale para artefactos cambiados. Verificar instalación desde el ZIP exacto y consistencia de commit/tag, SBOM y fuente. GitHub admite archivos de release menores de 2 GiB; el ZIP de referencia 477.454.875 bytes cabe, no implica permiso de publicación ([GitHub Docs](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)).

## 4. GitHub
Crear primero draft release, seleccionar tag del commit aprobado, marcar pre-release. Adjuntar archivos anteriores, revisar enlaces de descarga de fuente correspondiente y hashes sin iniciar sesión distinta del titular cuando corresponda. Habilitar private vulnerability reporting y comprobar canal. Solo titular o autorizado confirma Publish release y visibilidad pública. Si se retira/reemplaza, conservar explicación y nueva huella/tag; no sustituir bytes silenciosamente.
