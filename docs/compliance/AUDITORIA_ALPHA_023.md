> **Informe histórico de revisión privada.** La decisión posterior de GPL y la separación de los runtimes de terceros se documentan en LICENSE_SCOPE.md y docs/RELEASE_PROCESS.md. Este informe no debe interpretarse como estado vigente de la edición online.

# Cierre técnico de revisión — 25 de diciembre de 2026
**Estado: copia privada, no publicar.** El propietario manifestó que quiere revisar la licencia y no autoriza todavía el grant global. No se ha creado LICENSE raíz, no se ha cambiado ningún titular ni se ha publicado nada. El producto Alpha 0.23 original, sus instaladores y proyectos se mantienen intactos. Esta copia sólo prepara el paso posterior.

## Resumen
| Área | Evidencia y resultado | Estado |
|---|---|---|
| Licencia de código integrado | Character y Optimization declaran GPL-3.0-or-later; demás código propio no licenciado globalmente. Análisis de integración previo conservado. | Decisión del titular pendiente |
| 22 assets Character | Hash y tamaño verificados; avisos CC0 y cabeceras/locks locales. | Procedencia local acreditada, preservar créditos; no recambiar licencia |
| Temas y banners | 6/6 generados con código original y mismos bytes, fuente incorporada | Procedencia verificada; licencia propia pendiente |
| NPC | 34 registros SHA-256 verificados; 13/13 regenerados desde script; ZIP de fixtures 6 y 12 entradas, CRC correcto y tipos evaluados | Datos sintéticos propios; grant pendiente |
| Logo anterior y evidencia visual | Copias excluidas; icono provisional generado con geometría sin asset externo | Marca anterior no autorizada; elegir política |
| Audio histórico | 62 efectos y 2 pistas no incluidos, tampoco copias históricas de código/referencia de juego; Media Studio adaptado para audio del usuario | No redistribuir material excluido |
| Runtime Windows/Linux | 87 METADATA por plataforma (75 primer nivel y 12 vendorizadas); 270 asociaciones de avisos; inventarios nuevos | Cierre binario pendiente; no se incluyen runtimes ni ejecutables |
| Textos de licencia faltantes | 32 avisos extraídos de sdist/etiqueta exacta y comprobados SHA-256; incluye LGPL 2.1 y avisos pygame, licencias PySide/Qt 6.8.3, flatbuffers, sentencepiece, tokenizers, certifi y tqdm | Mejora de avisos; no acredita toda fuente nativa |
| Fuentes de código | 5 sdists exactas verificadas por SHA-256 PyPI; 7/7 archivos certifi y 31/31 tqdm coinciden en cada plataforma | Fuentes archivadas separadas para estudio, no implican cumplimiento del conjunto |
| Modelos/voz | Catálogo y términos separados; sin pesos ni grabaciones redistribuidos | Verificar model cards y derechos antes de empaquetar pesos |

La lista de 111 archivos excluidos/reemplazados incluye derivados generados (PE/manifiesto), bancos multimedia históricos, material de referencia/capturas y el logo original (sustituido provisionalmente). No se borraron originales de la base. Todos los motores y utilidades conservados, excepto la instalación automática de efectos históricos ya ausentes. Las herramientas EDIE restantes están en revisión de alcance del titular; no confundir publicación con la del juego.

## Pruebas de la copia privada
- 3/3 pruebas de Media Core (guardar sin pistas, rechazar audio activo ausente antes de escribir, importación WAV local de prueba y restauración), PASS.
- Media Studio real Qt offscreen: apertura e importación de imagen de prueba PASS.
- Workspace Fluid / Ligero, galería, filtros y catálogo real PASS.
- 10 pruebas de vestuario y materiales Character PASS.
- Constructor PE: stub GUI x64 regenerado con el icono provisional, fuente PowerShell embebida coincide byte por byte con bootstrap (prueba estructural, no Windows nativo).
- Los informes anteriores Alpha 0.23 completos en Ubuntu se mantienen históricos; **no** se repitieron en esta copia, ni se reconstruyeron instaladores con esta revisión.
- No hubo nueva licencia, firma de ejecutables, publicación, validación física en Mint/Ubuntu/Windows ni dictamen jurídico.

## Qué decidir para publicar
1. Leer docs/LICENSE_DECISION.md. Si el titular autoriza GPL-3.0-or-later en código propio, definir el alcance exacto de EDIE, contribuciones, assets y marca. No sustituir ni extender las licencias de terceros. Añadir LICENSE raíz y manifiesto de alcance cuando exista la autorización expresa.
2. Auditar el historial Git existente antes de hacerlo público: .gitignore no elimina lo ya incluido en commits. Recomiendo repositorio nuevo a partir del árbol saneado aprobado, no publicar el historial antiguo con recursos pendientes. Guardar el repositorio previo en privado.
3. Publicar primero sólo el código aprobado, con fixtures, licencias de terceros y receta de compilación; el ZIP de fuente no necesita distribuir los binarios privados de librerías.
4. Para los instaladores, completar fuentes correspondientes de Qt/PySide6/Shiboken, FFmpeg separado y del wheel OpenCV, SDL/pygame y demás componentes/copyleft; comprobar permisos de redistribución de DLL Microsoft y avisos nativos, modelos embebidos y mecanismo de suministro. Resolver cualquier incompatibilidad. Reconstruir artefactos con fuente y licencias finales, comprobar hashes y realizar validación nativa. No publicar los ZIP/.deb privados Alpha 0.23 anteriores como si esta revisión autorizara su redistribución.

Textos originales en LICENSES, avisos nuevos con procedencia en upstream-notices/PROVENANCE.json. Documentación técnica y verificación de evidencia, no certificación ni asesoramiento jurídico.

Inspección de fuente: 471 archivos Python sin errores sintácticos; 1.048 rutas visibles por Git en el árbol de revisión; no se encontraron coincidencias con patrones comunes de tokens/llaves privadas en textos inspeccionados. No es auditoría exhaustiva de secretos ni del historial Git.
