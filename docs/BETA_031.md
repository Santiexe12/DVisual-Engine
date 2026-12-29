# D’Visual Engine — Beta 0.31.0 · Face Map

Suite local de herramientas para creadores independientes de videojuegos. Esta Beta integra Face Map con los estudios de personajes, captura de movimiento y animación, además del espacio de trabajo, Engine Connect y Production Studio.

## Novedades

- Anotación anatómica RGB con edición reversible y vistas progresivas.
- Ajuste de rasgos sobre hm08 mediante el flujo Character / Blender / MPFB2.
- Captura y calibración de expresiones y manos, integración con Facial y Animation, y exportación GLB.
- Guías en español e inglés, ejemplos sintéticos y revisión de resultados.
- Identidad visual con el logotipo oficial y lanzadores gráficos de Windows y Linux.
- Instalación con dependencias verificadas desde sus proveedores originales, comprobación de integridad y acceso directo de Windows.

## Descargas

- **Windows x64 (Windows 10/11):** extrae todo el ZIP y abre `DVisualEngine_Setup.exe`. Mantén `Installer_Files` al lado del ejecutable. El EXE no está firmado digitalmente.
- **Linux amd64 (Ubuntu 24.04 / Mint 22):** abre el archivo DEB con el gestor gráfico de paquetes.
- **Paquete completo:** ambos instaladores visibles, documentación en `Docs/` y licencias y avisos en `Licenses/`.
- **Código fuente:** archivo ZIP y etiqueta `v0.31.0-beta`. Verifica los paquetes con `SHA256SUMS.txt`.

Los instaladores requieren Internet durante la preparación inicial y al menos 3 GB libres. No requieren instalar Python global. Cierra los estudios y conserva tus proyectos antes de actualizar.

## Estado de la Beta

Se comprueban los manifiestos y recursos de los paquetes, la extracción de iconos y el acceso directo mediante las API de Windows, y el progreso bajo bloqueo temporal de archivos. Face Map se ha ensayado con datos sintéticos y la exportación GLB con Blender/MPFB2 y Godot. Quedan pendientes la instalación completa en equipos físicos, las pruebas con cámara y rostros reales, y la evaluación de rendimiento con 4 GB.

Consulta la [guía de Face Map](https://github.com/Santiexe12/DVisual-Engine/blob/v0.31.0-beta/FACE_MAP.md) y el [informe de verificación](https://github.com/Santiexe12/DVisual-Engine/blob/v0.31.0-beta/docs/face-map/QA.md). Código propio GPL-3.0-or-later, con los términos de terceros conservados.

## English

Beta 0.31.0 introduces Face Map: reversible RGB anatomical annotation, progressive views, hm08 fitting, expression and hand tracks, Character/Facial/Animation integration and GLB export. Includes the official logo, graphical online installers, complete documentation and licenses. Windows x64: extract the entire ZIP and run the setup EXE (unsigned). Linux amd64: open the DEB in the package manager. Internet is required for first setup. Experimental pre-release; full physical hardware and real camera validation remain pending.
