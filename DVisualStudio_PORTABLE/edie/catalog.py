# Name, purpose, line art in a 32 px square
GROUPS = {
'Estudios': {
 'combat':('Audio Studio','Asignar efectos WAV a eventos, avisos y rondas.', '4 13 8 13 8 20 4 20 4 13;12 7 16 7 16 26 12 26 12 7;20 11 24 11 24 22 20 22 20 11;28 14 28 19'),
 'media':('Media Studio','Música global, galería de carga y efectos del Mundo 2.', '3 6 29 6 29 26 3 26 3 6;4 22 11 15 17 21 21 17 28 24;19 14 19 10 25 9 25 13'),
 'batch':('Optimization Studio · Lotes','Procesar carpetas de modelos y texturas con Blender.', '3 11 16 4 29 11 16 18 3 11;3 16 16 23 29 16;3 21 16 28 29 21'),
 'godot':('Godot Studio','Ejecutar el proyecto, guardar un respaldo o vincular fuentes.', '4 25 4 7 10 7 12 12 16 5 21 12 24 7 28 7 28 25 4 25;10 17 12 17;20 17 22 17;13 21 19 21')},
'Bibliotecas': {
 'biblioteca_assets':('Recursos','Analizar, asignar y respaldar modelos, imágenes y sonidos.', '3 9 13 9 16 12 29 12 29 26 3 26 3 9;9 18 23 18;9 22 18 22'),
 'gestor_audio':('Sonido y mezcla','Organizar grabaciones, revisar faltantes y calcular niveles.', '3 16 7 16 10 8 14 25 18 4 22 22 25 16 29 16'),
 'biblioteca_mixamo':('Animaciones','Examinar bibliotecas de FBX y ZIP y proponer clips.', '5 6 27 6 27 26 5 26 5 6;13 11 21 16 13 21 13 11'),
 'gestor_mixamo':('Gestor Mixamo','Clasificar descargas y asignar movimientos por personaje.', '16 3 19 6 16 9 13 6 16 3;5 10 16 14 27 10;16 10 16 19 8 28;16 19 24 28')},
'Personajes': {
 'Crear_personaje':('Crear personaje','Preparar modelos, piezas y texturas. Otros formatos usan Blender.', '11 9 14 4 19 4 22 9 19 15 14 15 11 9;5 27 6 22 13 19 20 19 26 22 27 27'),
 'Crear_traje':('Traje FBX a TRES','Adaptar un traje al esqueleto del jugador original.', '4 9 12 5 16 10 20 5 28 9 26 15 23 14 23 27 9 27 9 14 6 15 4 9'),
 'inspect_fbx':('Inspector FBX','Consultar duración, malla, huesos y desplazamiento.', '4 7 13 3 22 7 22 17 13 22 4 17 4 7 13 12 22 7;13 12 13 22;20 19 28 27'),
 'duplicates':('Revisar duplicados','Apartar trajes repetidos y carpetas huérfanas con confirmación.', '10 9 26 9 26 26 10 26 10 9;6 21 5 21 5 4 20 4 20 5;14 17 17 20 23 14')},
'Interfaz': {
 'hud_editor':('Interface Studio','HUD, menús, imágenes, GIF, ruleta, distribución y tipografía.', '3 6 29 6 29 26 3 26 3 6;8 11 16 11;8 16 12 16;20 22 25 22 25 18 20 18 20 22'),
 'round_editor':('Rondas','Asignar carteles animados y voces por número de ronda.', '7 28 7 4 17 4 20 7 28 7 28 19 20 19 17 16 7 16'),
 'hud_install':('Vincular HUD','Instalar el observador de Godot con respaldo del proyecto.', '12 20 20 12;11 15 6 20 6 25 12 27 17 22;15 10 20 5 26 6 26 12 21 17'),
 'install_test_rooms':('Mundo Test','Instalar las salas 3D de HUD, texturas, rondas y ruleta.', '3 11 16 4 29 11 29 26 3 26 3 11;12 26 12 16 20 16 20 26')},
'Generadores': {
 'generar_texturas_fortaleza':('Fortaleza','Generar cinco texturas y sus mapas normales en PNG.', '4 6 28 6 28 26 4 26 4 6;4 13 28 13;4 20 28 20;16 6 16 13;10 13 10 20;22 13 22 20;16 20 16 26'),
 'generar_sonidos':('Efectos de sonido','Exportar el banco de efectos de EDIE en WAV.', '4 13 10 13 16 7 16 25 10 19 4 19 4 13;21 12 23 16 21 20;25 8 29 16 25 24'),
 'generar_extras':('Efectos extra','Exportar latidos, animales y avisos del juego.', '3 17 9 17 12 7 17 25 21 13 24 17 29 17;23 4 23 10;20 7 26 7'),
 'generar_voces':('Voces de relleno','Crear murmullos OGG a partir de frases.txt con FFmpeg.', '12 6 16 4 20 6 20 15 16 18 12 15 12 6;7 13 8 18 12 22 20 22 24 18 25 13;16 22 16 28;11 28 21 28')}}
TOOLS={k:v for g in GROUPS.values() for k,v in g.items()}
