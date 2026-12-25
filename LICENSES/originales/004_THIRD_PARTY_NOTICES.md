# Terceros
| Componente | Uso | Licencia | ¿Se distribuye aquí? |
|---|---|---|---|
| MPFB2 2.0.18 (makehumancommunity/mpfb2) | motor humano, lo usa el worker | código GPL-3.0; recursos CC0-1.0 | No: lo instala `setup` |
| Blender / módulo `bpy` | ejecuta el worker | GPL-2.0-or-later | No |
| NumPy | mediciones y malla | BSD-3-Clause | No (pip) |
| jsonschema, referencing, jsonschema-specifications, rpds-py, attrs | validación | MIT | No (pip) |
| typing_extensions | dependencia de referencing | PSF-2.0 | No (pip) |

Créditos de MPFB2: equipo de MakeHuman Community. Avisos originales en LICENSES/.

## Recursos distribuidos
| Recurso | Autor | Licencia |
|---|---|---|
| Ojos low-poly y textura marrón (MakeHuman) | Data Collection AB, Joel Palmius, Jonas Hauquier | CC0-1.0 |
| Calcetines de prueba (MPFB2, solo tests) | sin declarar | CC0-1.0 |
| Algodón Fabric080, vaquero Fabric069, lana Fabric019 y cuero Leather030, a 512 px | ambientCG (Lennart Demes) | CC0-1.0 |
| Modelos de prueba (solo tests), con ropa de MakeHuman | Data Collection AB, Joel Palmius, Jonas Hauquier | CC0-1.0 |

## Visor U1 de la suite

El visor usa interfaces OpenGL/WGL/GDI (Windows) o GLX/X11/libGL (Linux) de la plataforma a través de ctypes de la biblioteca estándar Python. Son componentes del sistema/controlador, no se redistribuyen ni se añaden paquetes pip. El motor y sus datos mantienen sus licencias y el lock upstream original. El código nuevo Character se entrega con GPL-3.0-or-later como el núcleo.
