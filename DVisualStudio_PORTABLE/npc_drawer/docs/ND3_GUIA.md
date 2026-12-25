# NPC Drawer — Guía de usuario (ND3)

## Abrir el estudio

Extrae el acumulativo completo; ejecuta DVisualStudio_Setup.exe junto al ZIP
interno, o extrae DVisualStudio_payload.zip a una carpeta nueva y ejecuta
el launcher que ya incluye la suite. Selecciona **NPC Drawer**. Se conserva
el logo, el catálogo de temas y el workspace W3; la entrada nueva se añade
al orden existente sin sustituir preferencias. También puedes abrir
`npc_drawer/ABRIR_EDITOR.bat` o, con Python >=3.11, NumPy 2.x, Pillow y Tk:

```sh
cd npc_drawer
PYTHONPATH=src python -m npc_drawer.ui
```

En Windows el adaptador busca el entorno npc privado existente o
DV_NPC_PYTHON; no descarga paquetes. Preparación local: README.md.
El motor CLI ND1/ND2 sigue disponible desde ABRIR_NPC_DRAWER.bat.

## Diseñar un escenario

1. Importar archivo compatible; elegir una nueva carpeta .dvworld. Para
   raster, indicar metros por píxel y rotación o dejar sin escala. El
   botón Escala calibra también después de importar, antes de dibujar
   geometría mundo; no recalibra silenciosamente entidades existentes.
2. Seleccionar superficie/piso explícito. Si solo hay imagen, elegir
   Área transitable, marcar vértices, Terminar trazo y altura Y. Esto es
   una declaración manual, no inferencia de colisiones. Obstáculo define
   geometría bloqueada. Mapa importado es la visualización real.
3. Polilínea: clics y Terminar trazo/Enter. Lápiz: trazo continuo muestreado.
   Curva solicita suavizado validado; si falla conserva la polilínea.
   Seleccionar ruta en biblioteca: la tabla y los nodos se sincronizan.
   Arrastrar nodo o usar flechas; snap proyector sobre su superficie.
   Ctrl/Shift seleccionan múltiples nodos; arrastre de filas o flechas ↑ ↓
   reordenan; doble clic en fila abre coordenadas, espera, velocidad y acción.
   Escape cancela el gesto, Ctrl+Z/Y deshacen/rehacen. Cambiar el tipo,
   nombre, carpeta, tags y otros campos desde Propiedades. Más contiene
   operaciones de dividir/unir, copiar/pegar, ajustar, simplificar,
   resample, tangentes y archivar. Una curva por tangentes solo se guarda
   si todos los segmentos muestreados pasan clearance.
4. Pincel zona: traza, radio mundo, nombre. Borrador: selecciona zona
   pintada y elimina celdas; una máscara completamente vacía requiere
   resolver sus referencias. Interacción y Portal colocan puntos reales;
   para el portal selecciona la superficie del segundo extremo explícitamente.
5. Pestaña Grupos → Nuevo; elige perfil, zona de aparición, ruta, horario y
   cantidad. Generar utiliza el motor de población ND2; las asignaciones
   respetan capacidad. Horarios → Nuevo → Bloque; asigna una ruta e
   intervalos en segundos (0–86400), incluidos cruces de medianoche.
   Los bloques se pueden arrastrar por tramos de 15 minutos. En el
   inspector del grupo, Asignar permite modificar ruta, horario, vivienda
   y trabajo. La pestaña NPC permite edición individual.
6. Validar consulta el planificador real en segundo plano y abre Problemas.
   Doble clic en un problema con referencia espacial centra su objetivo.
   La ruta dibujada es intención; el trazado navegado es otro overlay.
7. Simular: seed, tick, play/pausa, velocidad 1/2/5/10, salto de reloj y
   condiciones declarativas. Ocupación muestra conteos por celdas reales
   de agentes del último tick. Exportar CSV/JSON del timeline. Las
   posiciones son del simulador ND2, no animaciones de modelos.
8. Guardar y Abrir restablecen el documento. Autosave a 60 s configurable
   en Más, revisiones atómicas y recuperación explícita. Guardar una
   revisión no marca guardados cambios posteriores. Proyecto portable
   empaqueta revisiones y blobs existentes.
9. Exportar: carpeta nueva, borrador explícito o producción (requiere
   guardar, sin errores críticos, aceptación de warnings). Opcional
   subset: conserva dependencias transitivas y contexto espacial completo.

## Organización y controles

La biblioteca usa páginas de 100 filas, búsqueda con debounce y
selecciones por UUID. Busca texto, etiquetas, nombre de grupo/NPC y
perfil; orden por nombre. La tabla de nodos paginada muestra ID, piso, XYZ, espera, velocidad,
acción y selección. Selección de una ruta centra sus nodos con doble clic.
El icono de color no es la única indicación: estado textual, dash y etiquetas.
Mini-mapa real con rectángulo de viewport; snap superficie, grid o segmento. Zoom de rueda anclado al cursor, mano o botón central, ajuste al mapa,
cuadrícula escala, coordenadas en barra inferior, paneles redimensionables,
modo Solo mapa. Más → Cambiar tema usa catálogo W3.
Los archivos de configuración del estudio están separados de los datos
del mapa.

La edición avanzada no sustituye todas las APIs de ND2: algunos campos de
condición y eventos complejos requieren intercambio JSON mediante
`behavior apply`; no ejecutar código en campos. Los detalles de UI
no cubiertos se registran en ND3_ACEPTACION.md.
