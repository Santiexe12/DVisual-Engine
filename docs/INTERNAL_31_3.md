# D'Visual Engine · Actualización interna 31.3
30 de diciembre de 2026 · Remasterización de HUD e interfaces

**Base comprobada:** `72db6ca` (Beta 0.30). Esta revisión es una rama de prueba interna, no una nueva versión pública ni un instalador distribuido. Conserva el formato de proyectos, preferencias, recursos y motores de la base.

## Cambios
- Workspace: navegación y jerarquía de acciones más claras, tarjetas con acento por estudio, barra superior y versión interna visible. Se conservan los cinco temas, fondos, escala de texto e idioma.
- Sistema de controles: estados de foco, hover, pulsación y deshabilitado; contraste calculado para los botones; paleta de controles nativos Qt; estilo compartido de escritorio clásico. Campos, combos, casillas, pestañas, listas, tablas, divisores, menús y barras de progreso.
- Nueve estudios: cabecera común, acciones de Profesional/Amateur, botones destacados, carriles con desplazamiento horizontal y acceso íntegro a las acciones profesionales. Sin cambiar los comandos existentes.
- Animation: zona de visor y línea de tiempo separadas por divisor vertical ajustable; transporte y edición desplazables.
- NPC Drawer: biblioteca con desplazamiento vertical y acciones/inspector/simulación con carriles horizontales.
- Project Hub, Engine Connect y Production Studio: cabecera, agrupación visual, operaciones primarias y cancelación. Diálogo de automatización por lotes y Diagnóstico con controles coherentes.
- Ajustes, galería de temas y EDIE: se reutilizan las reglas y preferencias del escritorio; se conservan las operaciones de los módulos.
- Compatibilidad: atajos de captura usan la clase QShortcut correspondiente a Qt 5/6. Los controles expansibles ceden espacio a las barras de acciones; se evita recorte vertical al aparecer una barra de desplazamiento horizontal.

## QA
En Linux con PySide2/Qt5 offscreen, datos temporales:
- Navegación, filtros, proyectos, personalización, escala 125 %, guías: `workspace/tests/check_hud_015.py home`.
- Las nueve interfaces en tamaños 1280×800 y 900×590: `workspace/tests/check_hud_015.py <studio>` (el modo profesional se selecciona explícitamente).
- Nuevo `workspace/tests/check_hud_313.py --qt`: contraste de los cinco temas y sus variantes por estudio, botones con estados, overflow real, selección y automatización, estado ocupado y deshabilitado.
- `qtui/check_controls.py`, Project Hub, publicación y diagnóstico (inventario temporal de la instalación), internacionalización Qt, Liquid en los tres perfiles, Workflow y Production (comparación/PNG/MP4 cuando FFmpeg está disponible).
- No se verificaron Windows real, PySide6 nativo, Tk con servidor gráfico, cámaras físicas, Blender/MPFB2, ni todos los motores y dependencias externos. No se generaron instaladores ni se sustituyó la release pública.
