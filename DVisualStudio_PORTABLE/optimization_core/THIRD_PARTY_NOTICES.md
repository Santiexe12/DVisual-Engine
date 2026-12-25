# Licencias y procedencia
Optimization O1: GPL-3.0-or-later (LICENSE), por integración de helpers GPL de Character. No se incluyen binarios, meshes de pruebas, modelos MPFB, librerías ni texturas. El código de base permanece en sus módulos originales.
- Character Alpha 0.4: character_core/src/character_core/workers/audit.py, shading.py, optimize.py, common.py, parts.py, rigging.py, humanoid.py, naming.py; reutilizados en el proceso Blender aislado (loop_triangles/estimaciones, análisis de skin, filtros de textura y color, helpers). Adaptación de saneamiento de rutas FBX de workers/exporting.py. Validación de GLB por export/gltf_check.py en el mismo proceso. No se reutiliza run() específico MPFB ni pose_clips. Ver character_core/LICENSE y THIRD_PARTY_NOTICES.md / LICENSES.
- Motion 0.5.0: export/blender_runner.py (detección/versionado) mediante namespace aislado de solo lectura; runner O1 propio para staging/progreso/cancelación. No se copian los módulos Motion/Animation.
- Blender (GPL) y NumPy (BSD) se ejecutan en la instalación existente del usuario. No se redistribuyen.
- Fixtures generados proceduralmente por tests/make_fixtures.py exclusivamente durante pruebas, no distribuidos como activos. Licencia de los modelos que el usuario importe permanece bajo su control; CREDITS.md y rig.json de origen se conservan como procedencia si están junto al modelo.

## O2
- Motion/Animation Alpha 0.4: `multicam_mocap_core/src/mocap_core/animation/editor/gl.py`, clase Renderer/contextos EGL/WGL, cámara y auxiliares; importados en namespace aislado, no modificados ni redistribuidos. El visor propio adapta cámara/matrices y dibuja mallas evaluadas por Blender. Consultar multicam_mocap_core/LICENSES y THIRD_PARTY_NOTICES de la base.
- Tk/Tcl, NumPy y OpenGL del entorno existente. No se incluye venv, DLL, recursos ajenos ni modelos de prueba.
