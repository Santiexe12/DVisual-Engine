# Face Map · Guía experimental Beta 0.31.0

Base de código Beta 0.30 · [English](docs/face-map/EN.md) · [Informe de pruebas](docs/face-map/QA.md) · [Manifiesto y licencias](docs/face-map/manifest.json)

![Comparación de un ajuste de prueba con coordenadas proyectadas de hm08](docs/assets/face-map-review.png)

La captura usa un personaje sintético. La izquierda muestra la referencia, la derecha el ajuste. Arriba se ve el frente y abajo el perfil. Los valores de error de esta imagen proceden de proyecciones generadas con el propio modelo.

## Pintar una zona del rostro

1. En **Movimiento**, abre **Face Map**. También puedes abrirlo desde **Personaje** para conservar el proyecto seleccionado. Elige 3, 6 o 20 vistas y acepta la primera referencia con la cara despejada.
2. **Asistido** muestra ocho zonas de color. El signo ! sugiere revisar puntos ausentes o proporciones inusuales. Es una guía geométrica que considera vistas neutras comparables cuando existen. **Automático** oculta el pincel y **Manual** deja elegir las zonas sin sugerir un orden.
3. Pulsa una zona. Con la cámara encendida, mantén el índice quieto unos instantes delante de ella, a distancia de la cara. Deslízalo sobre la zona en pantalla y retira la mano. Evita tocar ojos o piel. Si la mano tapa el rostro o se pierde el seguimiento, repite el trazo. Con la cámara apagada, arrastra el ratón sobre la foto. Si faltan puntos, la guía indica dónde hacer clic primero.
4. Revisa los puntos blancos y pulsa **Aplicar trazo** o **Repetir**. Deshacer y rehacer funcionan por pincelada. Guarda la sesión para conservar el historial. Las fotografías requieren una selección expresa. La geometría, incluidas las pinceladas, es información personal.
5. Completa las vistas. En **Personaje**, pulsa **Crear y ajustar rostro** o abre un personaje neutral existente y pulsa **Ajustar mi rostro**. La comparación 3D aparece al terminar. **Ver zonas corregidas en 3D** resalta las regiones de la malla hm08 que corresponden a tus correcciones. Confirma **Aplicar en nueva revisión** solo si el resultado te convence.

La pintura se registra en coordenadas de la referencia y se proyecta sobre la cara mediante puntos de seguimiento. Cada trazo propone pequeños desplazamientos de los puntos cercanos de esa región. Los colores sirven de guía. La piel exportada conserva sus materiales. El ajuste usa referencias neutras y controles de MakeHuman compatibles. Las expresiones y las vistas de validación quedan fuera del ajuste neutral. Una foto sin detección necesita puntos manuales. Para ajustes individuales, abre **Editar puntos y ajustes**.

## Abrir sin cambiar tu instalación

1. Extrae el ZIP completo en una carpeta nueva. Conserva la instalación de 0.30. Esta entrega contiene fuentes y requiere un entorno de desarrollo ya preparado. Los enlaces de descarga del README histórico siguen apuntando a la versión pública 0.30.
2. Usa el entorno de seguimiento de D’Visual con Python 3.11, Qt 6, Pillow, NumPy, OpenCV y jsonschema de los locks. Para reconstrucción usa Blender y la instalación de MPFB2 2.0.18 administrada por Character. Revisa [Desarrollo](docs/DEVELOPMENT.md) y [el manifiesto](docs/face-map/manifest.json). La aplicación no descarga pesos al iniciar.
3. Desde DVisualStudio_PORTABLE ejecuta `python face_map_studio.py`, o abre Face Map desde Facial, Motion o Character en esta copia. Desde Character se pasa la ruta activa. Evita editar ese proyecto a la vez en ambas ventanas. Al terminar, vuelve a abrir el proyecto en Character para ver la nueva revisión.
4. Para revisar el ejemplo sin cámara, elige **Abrir sesión** y selecciona una copia de `multicam_mocap_core/examples/face_map_synthetic`. La muestra incluye tres conjuntos de puntos proyectados sin fotos. Crea un personaje neutral, pulsa **Ajustar mi rostro** y compara. Puedes validar el formato sin abrir Qt con `python face_map_studio.py --inspect multicam_mocap_core/examples/face_map_synthetic`.

## Capturar y marcar

Usa referencias propias o autorizadas. Mantén la misma focal, una iluminación homogénea y expresión relajada. La cámara y el importador reutilizan el registro local de detectores y solicitan consentimiento si falta una descarga. Para colocar puntos sin modelos, abre **Editar puntos y ajustes** y elige **Importar sin detectores**. Confirma el ángulo indicado únicamente si coincide con la foto y marca a mano un mínimo de seis puntos bien distribuidos por vista. Cuantos más puntos visibles y precisos, mejor. La pose manual queda declarada por el operador.

Selecciona 3, 6 o 20 y elige una vista en la lista. Usa **Foto en 2 s**, importa JPEG/PNG/WebP o autoriza la captura estable para esa vista. Corrige encuadre, desenfoque o luz cuando se indiquen. Para ampliar el perfil, cambia el número hacia arriba. Las tres primeras son frontal y dos perfiles. Las seis añaden dos vistas a 40° y una inclinada. El perfil completo separa trece neutrales de ajuste, una frontal de validación y seis expresiones. Los ángulos son orientativos. La comprobación automática de pose depende del modelo cargado.

En **Editar puntos y ajustes**, activa **Fuente ya reflejada** solo si la imagen de entrada está invertida. **Espejo** cambia exclusivamente lo que ves. Izquierda y derecha corresponden al sujeto. Elige la frontal ya aceptada, coloca la cabeza igual que en la foto y activa la cámara. Selecciona una región, el punto y la acción. Pulsa **Activar**, señala a distancia y mantén el índice unos 450 ms. Para dos límites usa ambos índices. En contornos recorre los puntos y pulsa **Fin de trazo**. Retira las manos, revisa los círculos y confirma con el botón o Ctrl+Intro. Pulsa Esc para cancelar. Si se pierde la cara, reactiva. Nunca presiones la piel ni los ojos.

Detén la cámara para editar con clic y flechas sobre la imagen. Ctrl+Z y Ctrl+Y recorren las ediciones. Usa **Excluir punto oculto** si un perfil oculta parte de la cara. Las orejas, las sienes y el nacimiento del pelo se marcan manualmente. La línea capilar no tiene correspondencia fija con el cráneo. Los recuentos indican cobertura de puntos. Las señales del dedo se trasladan por centro y ancho facial. Corrige con ratón si la pose cambió. Las curvas de contorno se guardan y se resumen por ancla.

## Ajustar, animar y exportar

- En **Personaje**, abre un proyecto paramétrico hm08 en reposo y expresión neutral o crea uno. Empieza con una copia de prueba. Activa la cobertura parcial solo si aceptas las limitaciones. El ajuste necesita al menos dos vistas útiles con separación angular. Los retratos expresivos quedan fuera del ajuste. Los controles sin datos suficientes pueden quedar sin ajustar.
- **Profesional** añade métricas. Un NME menor indica menos error de reproyección relativo al ancho anotado. El cálculo usa coordenadas relativas. Para liberar memoria se cierra la cámara al iniciar trabajos. Comprueba los cambios con el deslizador de giro, ajusta controles y confirma **Aplicar en nueva revisión**. Las métricas originales no evalúan ediciones manuales posteriores. Conserva la revisión anterior para revertir desde Character. Una discrepancia de versión requiere abrir de nuevo y ajustar.
- Para el perfil de 20, exporta si quieres una capa UV RGBA de 1024. Las zonas transparentes conservan el material base al superponerlas. Revisa sombras, vello, ojos y costuras antes de usarla. La capa se guarda aparte. No se instala automáticamente como piel.
- En **Movimiento**, activa la vista 3D en vivo si quieres ver los puntos hm08 deformados y las líneas de las manos. Vuelve a activar la cámara, mira al frente, graba con las manos abiertas dos segundos y después haz expresiones y movimientos de dedos. Comprueba qué letra aparece al levantar cada mano. Si aparecen cruzadas, corrige la opción de etiquetas anatómicas antes de otra toma. La primera parte se usa como neutral. Las muestras débiles no generan un rango nuevo.
- Guarda la toma antes de cerrar. Abre la subcarpeta Facial en Facial Studio para editar las curvas. Para añadir dedos a una animación corporal, selecciona un NPZ canónico sincronizado desde el inicio de la toma. Se escribe una copia. Los tiempos sin datos conservan el cuerpo de entrada.
- Selecciona si quieres incluir toma y rotación de cabeza. Exporta a una carpeta nueva y revisa performance.json. El GLB animado usa las curvas de la última toma en memoria. Si editaste las curvas después en Facial, exporta desde ese estudio. El registro opcional en Project Hub apunta al GLB local. Para comprobarlo en Godot 4, importa el GLB en una carpeta de proyecto y reproduce FaceMap desde AnimationPlayer.

## Datos y contratos

Guarda geometría solo si quieres conservarla. Las fotos son efímeras por defecto. Guardar con fotos crea PNG locales normalizados. Las revisiones viejas conservan sus fotos aunque desactives la opción después. Para eliminarlas, cierra la aplicación y borra únicamente la carpeta de sesión que creaste y sus copias autorizadas. El borrado ordinario no garantiza eliminación forense. No compartas sesiones, NPZ, texturas ni mallas personales sin permiso.

Dentro de `multicam_mocap_core/src/mocap_core/face_mapping`, Session gestiona la edición. Coordinator asocia ambas detecciones a una imagen, tiempo y número de cuadro. El cálculo usa píxeles sin espejo, x derecha, y abajo y profundidad de cámara positiva. Los puntos 3D hm08 usan la base original en decímetros y la malla evaluada en metros se reorienta antes del ajuste. El optimizador alterna pose PnP, ajuste acotado y pérdida robusta. Proyección por vista con focal aproximada y K opcional. La forma neutral y la calibración quedan versionadas por separado.

[Catálogo](docs/face-map/anchors.json) y esquemas JSON Schema en docs/face-map. La matriz face_xy de observations.npz almacena [vista,45,2] en el orden de anchors.json. valid separa ausencias. source usa 0 ausente, 1 automático, 2 dedo y 3 manual. quality es heurística. hands.npz guarda [N,2,21,2] en píxeles, XYZ local de mano [N,2,21,3], validez, estado, calidad, flexión y apertura lateral en radianes. L precede a R. El reloj usa nanosegundos. Las pistas faciales mantienen [Facial v1](DVisualStudio_PORTABLE/multicam_mocap_core/docs/FACIAL_CONTRACT.md).
