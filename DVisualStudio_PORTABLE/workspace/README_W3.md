# D’Visual Studio · Alpha 0.9 Workspace Studio W3

W3 conserva W1 y W2 y unifica los cinco editores de escritorio mediante `workspace/studio.py` (Tk/ttk nativo, sin dependencias obligatorias nuevas).

## Uso
1. Extraer el ZIP exterior completo y ejecutar `DVisualStudio_Setup.exe`.
2. Abrir el acceso directo DVisual Studio 0.9 W3. Se instala en `%LOCALAPPDATA%/DVisualDesktop/Alpha_0.9_W3`, no sobre W2.
3. En Personalizar HUD elegir tema, acento global o por estudio, tipografía, escala e icono. Aplicar y abrir un estudio. La apariencia se lee al iniciar cada editor; cerrar y reabrir el estudio para aplicar cambios posteriores.
4. Arrastrar los separadores de Character, Animation, Facial y Optimization. Se recuerdan las proporciones en `studio_panels.json` junto a `workspace.json`. Ctrl+Alt+0 restablece las proporciones del editor activo. Motion mantiene sus cuatro pestañas de flujo.
5. El sistema LEGO, fondos de imagen/GIF, música y paquetes `.dvtheme` se conservan en el lanzador; el fondo no sustituye la vista 3D, ni se reproduce una segunda instancia de música dentro del editor. La música sigue la política definida en W2. Los colores de geometría, curvas, marcadores de tiempo y previsualizaciones técnicas no se alteran para preservar su lectura.

## Alcance
Se han cambiado exclusivamente cinco entradas UI de estudios, una biblioteca común, el lanzador y documentación/pruebas. Los núcleos de procesamiento, exportación, captura, MPFB2 y animación permanecen idénticos byte a byte. W3 no es una migración Qt ni un editor de piezas universal dentro de cada estudio. Ventanas y controles existentes siguen utilizando Tk. El logo oficial y las preferencias locales se conservan; no hay nueva dependencia de Internet. Los recursos opcionales de W2 mantienen sus condiciones.

## Validación realizada
- Cinco interfaces reales abiertas y cerradas en Linux/Xvfb (1366×768) en Deep Ocean y Light Studio, incluyendo icono personalizado, acento, tipografía y controles inferiores visibles. Pruebas de arrastre/persistencia de separadores en los cuatro editores con paneles.
- Ocho pruebas heredadas W1/W2, incluyendo interfaz, persistencia y audio de prueba con FFplay (SDL dummy), aprobadas.
- Sintaxis Python completa y comprobación SHA-256 del paquete/archivos; instalador PE x64 recompilado con el hash del payload W3. No se ejecutó el instalador en Windows, no está firmado digitalmente. Las pruebas de cámara, audio físico, generación real MPFB2, exportación y rendimiento en la PC no se repitieron: no se modificaron sus motores.
- `python workspace/tests/check_w3.py animation deep_ocean` ejecuta una comprobación gráfica individual (requiere display y dependencias del módulo). Sustituir `animation` por los otros IDs. La prueba no necesita una cámara ni abre proyectos reales.

## Limitaciones
Las pantallas muy pequeñas o escalas de texto altas pueden requerir ampliar o ajustar paneles; no se garantiza que todos los diálogos se adapten a cualquier resolución. Las capturas de prueba no son una certificación del aspecto nativo de Windows. Los temas afectan a la interfaz del editor, no a las mallas ni a los materiales. Las preferencias de paneles son locales, separadas de los archivos portátiles de tema.
