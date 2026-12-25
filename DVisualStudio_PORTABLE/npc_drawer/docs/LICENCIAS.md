# Licencias y distribución ND1

No se modifica ninguna licencia de la suite base ni se declara licencia global
del proyecto. Código nuevo y fixtures sintéticos creados para este encargo;
se entregan como fuente para el propietario. No se agregan assets de terceros,
modelos, texturas o sonidos de videojuegos. No se redistribuyen motores, wheels
ni bibliotecas binarias nuevas.

Dependencias de ejecución local: Python (PSF), NumPy 2.x (BSD-3-Clause;
metadata de 2.3.5 incluye avisos de componentes); Pillow 10.4–13.x
(licencia permisiva en cada versión; metadata de 13.0.0: MIT-CMU, LICENSE).
Opciones de verificación: jsonschema 4.26 (MIT); psutil 7.2.2 (BSD-3-Clause,
muestreo de memoria, solo benchmark). Revisar el LICENSE de cada wheel fijado
si se desea redistribuirlo; esta entrega no los empaqueta.

Herramientas externas instaladas por separado: Blender 4.3.2 (GPL),
Godot 4.8 (MIT). No se empaquetan ni requieren para abrir raster/OBJ/GLB.
No se incluyen addons de terceros. El constructor EXE es el mismo de la base,
se conserva su fuente original y se actualiza exclusivamente el script
PowerShell de instalación. El EXE reconstruido es sin firma.
