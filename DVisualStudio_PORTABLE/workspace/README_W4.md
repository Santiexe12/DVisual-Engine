# Workspace W4 · Alpha 0.10.2
Cambio de interfaz del launcher; no se modifican los siete estudios ni su funcionamiento.
- La imagen seleccionada en la Alpha anterior se conserva (misma configuración y biblioteca de imágenes).
- Fondo real en todo el tablero, fijo al desplazarse. Ya no hay banner de 170 px.
- Las tarjetas son superficies RGBA de Canvas; no se superpone un frame opaco del tamaño del tablero. Los botones y el campo de búsqueda conservan controles Tk nativos. La barra lateral y superior permanecen sólidas para facilitar lectura.
- Personalizar HUD > Apariencia y fondos: Rellenar (recorte centrado, predeterminado), Ajustar (imagen completa), Estirar; oscurecimiento/teñido 0–85%; opacidad de las tarjetas 55–100%. La foto original no se modifica.
- Se conservan orden LEGO, anchos, alturas, visibilidad, fuentes, acentos, iconos, listas de música y proyectos. Los temas viejos se migran aditivamente y los nuevos conservan las opciones de fondo en el .dvtheme.
- Paneles de tamaño adaptable, acciones compactas y lista lateral desplazable. Acceso al editor desde el lateral y al pie del tablero.
- PNG/GIF funcionan con Tk/stdlib; Pillow opcional aporta reescalado de mejor calidad. GIF animado se actualiza solo si está activo; el render nativo sin Pillow puede ser más lento a resoluciones grandes. No se añaden dependencias obligatorias.
- El fondo del usuario NO se incluye en el ZIP; se reutiliza el archivo previamente importado en los datos locales de DVisualDesktop. Si se eliminó o movió fuera de esos datos, volver a importarlo.
- Pruebas: geometría de encuadre, RGBA, reescalado nativo RGB, preferencias y tema portable (W4); pruebas W2 de migración y tema. Prueba Tk nativa incluida pero pendiente: el servidor gráfico Xorg no pudo abrir el socket en el entorno Linux. Ejecutar `python workspace/tests/check_w4.py --gui` con pantalla para validar composición, scroll y reapertura. Instalación y apariencia en Windows pendientes.
