# D’Visual Studio · Alpha 0.17

## Uso del visor

Haz clic en el visor y arrastra con el botón izquierdo para girar. Desplaza con el botón central en Animation, Character, Motion y Optimization. El derecho desplaza en Facial, Motion, Character y Optimization. Animation conserva Mayús y arrastre para desplazar y el botón derecho para girar. La rueda acerca o aleja.

- **F** encuadra conservando el ángulo. **Inicio** restablece el ángulo del estudio y encuadra. **Esc** interrumpe el gesto dentro del visor.
- En **Vista…** elige frente, atrás, izquierda, derecha, superior o perspectiva inicial. La vista ortográfica conserva la escala en el pivote. Los ejes X, Y y Z son rojo, verde y azul.
- **Material** utiliza el color base disponible y las texturas que entregue el estudio. **Sólido** resalta el volumen. **Aristas** dibuja los triángulos. **Normales** muestra su orientación en coordenadas de cámara cuando hay shader. Ajusta el fondo, la exposición en pasos de medio EV y la luz. El modo compatible usa luces fijas.
- En **Animation**, activa el esqueleto con el control existente. Desmarca «Esqueleto a través de la malla» para que las superficies oculten articulaciones durante el dibujo y la selección. Con rayos X activados se puede alcanzar el objeto detrás del cuerpo. Selecciona una articulación y usa **Encuadrar articulación**. Las ediciones y anclas siguen en las herramientas del editor.
- **Character** presenta el modelo en vivo. «Cabeza» usa los vértices del cuarto superior cuando la geometría está disponible. La vista PNG de calidad sigue separada. **Facial** mantiene el ángulo al alternar Original y transferencia. Sin geometría muestra los datos disponibles. En ambos estudios la cámara solo modifica la vista.
- En **Optimization**, elige LOD, clip o morph y pulsa **Cargar vista**. Cambia Original/Resultado para comparar con la misma cámara y tiempo normalizado. Usa **Textura**, **Color**, **Arcilla** o **Malla**. El recuento del visor corresponde a los triángulos cargados de la pieza. El informe incluye la geometría completa. **Ver cifras** despliega el informe en ventanas pequeñas.
- **Motion** proyecta las posiciones en metros en una vista de datos 2D. El ámbar identifica articulaciones retenidas o predeterminadas. **NPC** conserva el mapa 2D. La rueda amplía alrededor del cursor y el botón central desplaza. La leyenda indica la capa, la escala, colisiones y navegación.
- Las preferencias de visualización se guardan por estudio en `%LOCALAPPDATA%/DVisualDesktop/visual`, o bajo `~/.local/state/DVisualDesktop/visual` si falta esa variable. **Restablecer preferencias** afecta solo al visor actual. F1 conserva las guías del estudio.

## Integración

El módulo se carga desde los adaptadores. Inicio no crea un contexto GL. No se incorporan bibliotecas obligatorias. Los modelos, texturas, rig, animaciones, clips, resultados y proyectos permanecen bajo control de sus productores originales.

La cámara usa float64, sistema dextrógiro y matrices transpuestas para OpenGL. El eje vertical de Character es Z. Los demás visores reciben Y vertical después de la conversión del productor. La distancia se calcula a partir de los semiejes de la caja proyectados sobre derecha, arriba y profundidad. El rayo sale del plano próximo. El puntero usa el rectángulo centrado de presentación. En Windows se consulta el tamaño físico del área cliente.

Cada contexto mantiene sus recursos en el hilo propietario. Se solicita GLSL 1.20 únicamente con GL 2.1 y GLSL suficientes. Un error de compilación o enlace libera el programa y permite la ruta fija. El shader calcula luz principal, relleno, contraluz y brillo. Invierte la gamma 2,2 del color de Character, Animation y Facial. Optimization entrega factores lineales. Las texturas de color usan la transferencia sRGB. La salida se codifica una vez. Es una previsualización del material base, sin mapas PBR adicionales. Los grupos translúcidos se ordenan por profundidad de su centro y no escriben profundidad. Los cruces dentro de un grupo pueden mostrar artefactos. En compatibilidad las piezas recortadas pueden conservar el tinte de la textura para respetar el canal alfa.

### Consumo

- Un redibujo pendiente por visor. Económico solicita unos 30 Hz. Equilibrado y Alto solicitan como máximo unos 60 Hz. El reloj del editor gobierna la reproducción. La vista no se actualiza periódicamente en reposo.
- En EGL, los topes de presentación son 640 × 480, 960 × 720 y 1440 × 1080 según el perfil, conservando proporción. Una lectura RGB8 máxima ocupa 4.665.600 bytes antes de copias de presentación. WGL presenta directamente. La cuadrícula tiene como máximo 58 líneas.
- Durante la interacción, con FBO disponible, Económico inicia con escala 0,75. Los cuadros lentos acumulados reducen la escala hasta 0,55. Tras unos 225–240 ms sin movimiento se restaura. Se conserva un único FBO reutilizable de aproximadamente 2,07 megapíxeles como máximo con color RGBA8 y profundidad de 24 bits. Sin FBO se usa el destino de ventana.
- Animation y Facial validan cada malla nueva y reutilizan la geometría evaluada del cuadro. Los VBO opcionales usan hasta 96 MiB por contexto. Al superar ese límite se conservan los arrays cliente. Optimization retiene hasta dos vistas y 64 MiB en texturas, con las imágenes limitadas por su productor a 256 píxeles de lado. Character conserva cuatro VBO y el protocolo de 192 MiB por archivo de arrays, texturas de hasta 1024 de lado y un control adicional de 256 MiB antes de cargar texturas. Los tamaños son presupuestos de datos, no medidas de VRAM física.
- Sin GL, cada estudio mantiene su salida de compatibilidad. Motion y NPC no necesitan GPU para sus vistas 2D.

## Reproducir las pruebas

Desde la raíz portable, usa directorios de prueba nuevos y un directorio de resultados existente fuera de la instalación. Las pruebas con Blender usan exclusivamente modelos incluidos o generadores de ingeniería. Los comandos que usan Qt requieren el enlace Qt del entorno de pruebas.

```text
python -B visual_core/tests/private.py
python -B visual_core/tests/check.py
python -B visual_core/tests/selected.py
python -B visual_core/tests/gui.py
python -B visual_core/tests/lod.py DIR_LOD DIR_RESULTADOS
python -B visual_core/tests/scenes.py DIR_LOD DIR_RESULTADOS
python -B visual_core/tests/live.py DIR_LIVE DIR_RESULTADOS despues
```

La prueba de Character anterior está pensada para EGL en Linux. En Windows con Python 3.11 x64, Tk, NumPy, Pillow y Blender en PATH, o en X11 para GLX, la comprobación nativa usa el contexto de la ventana y no fuerza lectura de píxeles.

```text
python -B visual_core/tests/live.py DIR_LIVE DIR_RESULTADOS nativo --native --tk
```

Para Qt nativo omite `--tk` y utiliza un escritorio real. Para medir la base, ejecuta el archivo live.py de 0.17 desde el directorio portable original con la misma carpeta de datos y la etiqueta antes. En Linux las pruebas gráficas usan EGL de escritorio. Las pruebas de APP con Qt usan el puente de la suite. El informe de la distribución distingue cada plataforma.

## Evidencias

[Antes](evidencia/antes.png) y [después](evidencia/despues.png) usan la misma instantánea, ángulo y resolución. [Modos](evidencia/modos.png) muestra material, aristas, sólido y normales. [Oclusión](evidencia/profundidad.png) compara profundidad y rayos X. [Pose](evidencia/pose.png) muestra el rig de ensayo y el objeto de contacto. [Facial](evidencia/morph.png) compara el mismo instante. [Original](evidencia/Original.png) y [LOD1](evidencia/LOD1.png) muestran la reducción real. Las escenas de ensayo no se cargan al iniciar los estudios.
