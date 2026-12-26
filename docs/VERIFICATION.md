# Referencia histórica: pruebas de Alpha 0.23 antes de la revisión de licencias
La copia privada de revisión no es el mismo artefacto binario. Consulte docs/compliance/AUDITORIA_ALPHA_023.md para las pruebas actuales.

# Verificación Alpha 0.23 — 25/12/2026
## Linux
- Usuariospace Ubuntu 24.04.3 amd64 (rootfs auténtico), aislado con namespaces/chroot. Xvfb X11 con autorización; bibliotecas de Ubuntu descargadas desde repositorios de distribución. Varios postinst de paquetes del sistema no pudieron completar por grupos/UID no representados por el namespace sin privilegios; se usaron las bibliotecas extraídas en el entorno aislado. No equivale a una instalación gráfica en un escritorio completo.
- 18/18 comprobaciones completas PASS: CPython privado 3.11.18, Qt 6.8.3, Tk 9.0.5 en X11 virtual, NumPy/Pillow, FFmpeg WAV→FLAC, FFprobe, identidad Linux, OpenCV/MediaPipe, PyTorch CPU, Fluid UI y UI de los nueve estudios. Ver verification-ubuntu.json; los detalles de saltos/avisos repetidos se condensan.
- Paquete .deb extraído: inventario SHA-256 íntegro de 28.864 archivos/entradas de runtime y preflight 6/6. Se detectó WM_CLASS diferente del nombre del lanzador en la primera prueba X11; se corrigió la identidad de Qt en Linux y el cierre normal devolvió 0. La corrección no cambia la identidad Windows.
- Pocket TTS real en Ubuntu con modelos españoles oficiales previamente preparados: 2 WAV válidos 24 kHz, duración 4,24 s y 2,64 s; una sola carga de modelo y voz. Tiempo total 3,23 s y 1,25 s en el servicio (sin contar el arranque del worker); cancelación sin WAV parcial. PortAudio importado, reproducción FFplay con backend de audio virtual. No se midió latencia ni RAM en el PC del usuario.
- Pruebas de contratos de núcleos Folder Optimizer, Asset, Voice y NPC en Python privado Linux: 59 PASS, 1 SKIP (no se cuenta como éxito).
## Windows
- Runtime privado original 0.22.3, sin alteración. Reconstrucción de Setup y payload Alpha 0.23, PowerShell parser/scriptblocks correctos.
- Worker de instalación probado en PowerShell sobre Linux, directorio de prueba aislado: 1.059 archivos de aplicación, 27.727 archivos de runtime con SHA-256 verificados. Se conserva la instalación previa cuando se instala la nueva versión en su ruta versionada.
## Pendientes antes de declarar compatibilidad certificada
- Instalación con el gestor gráfico real en Mint 22.x (Cinnamon) y Ubuntu 24.04 (GNOME/Wayland), anclaje y desinstalación; Windows nativo y sus clics de instalación, anclaje y cierre.
- Cámaras, audio físico, Blender/MPFB, Godot, GPU/driver, rendimiento del equipo de 4 GB y pruebas de flujos específicos no cubiertos.
- Licencia de suite, revisión de derechos y cumplimiento de redistribución de bibliotecas y recursos. No se publica nada ni se afirma certificación de estabilidad.
