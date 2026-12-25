# Asset Studio — Alpha 0.10 / A1 + A2

## A1 — Biblioteca y análisis
Abre Asset desde el launcher. Selecciona una carpeta que contenga recursos sueltos o ZIP (sin descomprimir). El índice se crea en memoria; «Guardar catálogo JSON» lo exporta con metadatos y rutas de origen.

Formatos reconocidos: FBX binario, GLB, glTF, OBJ, PNG, JPEG, WebP, SVG, TGA, WAV, OGG, MP3. La disponibilidad de medidas, geometría, rig, resolución y duración depende del formato: el lector no es un importador 3D completo. FBX ASCII se clasifica por nombre; dimensiones FBX/OBJ son estimaciones y no garantizan unidades reales. Resolución se lee de PNG/JPEG compatibles; duración de WAV/OGG compatibles. Los modelos con animación sin malla se separan. PBR se agrupa por carpeta y nombre base, no por análisis visual de píxeles.

Busca en español o inglés con diccionario, aplica filtros de tipo, rig y triángulos. Afinidad es una puntuación heurística, no un porcentaje de certeza.

## A2 — Referencias, recomendaciones y exportación
«Leer proyecto Godot» reconoce referencias literales res:// de GD/TSCN/TRES y las convenciones del catálogo EDIE. No interpreta rutas dinámicas, no modifica código ni registra recursos automáticamente. Selecciona una referencia para priorizar candidatos con el comparador EDIE. Revisa los datos, luego elige «Copiar recurso a carpeta». Se crea una subcarpeta nueva y no se sobrescribe una instalación existente. El destino puede ser una carpeta de assets de tu proyecto; la asignación a la escena se hace manualmente.

glTF/GLB: copia también dependencias locales accesibles dentro del mismo directorio o ZIP. Se bloquean referencias remotas y rutas que escapen del directorio. OBJ con MTL externo se rechaza para evitar exportar un modelo incompleto (convertir a GLB o copiar manualmente). FBX puede contener dependencias externas no detectadas; verifica sus texturas en Blender/Godot. PBR copia sus mapas del grupo si dejas marcada la opción. No se cambian nombres ni materiales.

Límites: 128 MiB por recurso analizable; 15.000 entradas por análisis; ZIP sin extracción general, sin RAR/7z. No se incorpora la .venv de EDIE ni caches de rutas personales. Solo se necesita Python con Tk; la suite Desktop usa Python 3.11 x64. No necesita Blender, Internet, Pillow ni NumPy para este módulo. No hay visor 3D propio en Asset; usa Character/Optimization para inspección adicional.

## Origen
Se reutilizan los lectores, diccionario, heurística y catálogo del código EDIE aportado. El código de instalación automática de EDIE se ha excluido del módulo integrado para impedir sustituciones accidentales. No se empaquetan otros generadores ni herramientas duplicadas. Antes de una futura publicación de código abierto revisa la titularidad/licencias de todos los componentes existentes.

## Verificación
Python 3.12 Linux: 3 escenarios automatizados de Asset (índice real, clasificación, agrupación, recomendaciones, exportación, dependencias, rechazo de rutas externas, referencias estáticas, migración y cancelación); W1 3 casos sin GUI; W2 2 casos sin GUI. Se analizó una biblioteca de 64 recursos reales de los paquetes aportados, incluida guitar2.fbx. GUI y ejecución del instalador en Windows pendientes; no se ejecutaron las pruebas GUI por ausencia de pantalla disponible.
