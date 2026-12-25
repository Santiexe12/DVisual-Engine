# D’Visual Studio
**Suite local modular para crear, preparar y organizar recursos de videojuegos.**

Alpha 0.22.3 · Windows x64 · [English](README.en.md)

D’Visual reúne nueve estudios en un espacio de trabajo común. Está pensado para creadores independientes que necesitan llevar personajes, animaciones, recursos y escenas desde la preparación hasta la integración con su juego. La versión de referencia incluye un instalador gráfico con un entorno privado de Python: no es necesario instalar Python globalmente ni utilizar una consola para el uso normal.

> **Estado:** Alpha. Esta documentación prepara una futura publicación open source. La licencia global aún no está autorizada y la distribución pública no se declara aprobada. Las licencias existentes por componente se mantienen. Consulta [aviso Alpha](docs/ALPHA_NOTICE.md) y [licencias](docs/LICENSE_DECISION.md).

## Estudios
| Estudio | Para qué sirve |
|---|---|
| Character Studio | Crear humanos 3D, ropa, materiales y exportar personajes mediante el flujo Blender/MPFB2. |
| Motion Studio | Captura corporal y de manos; requiere cámaras/dispositivos compatibles para capturas reales. |
| Animation Studio | Transferir, revisar y editar animaciones. |
| Facial Studio | Trabajar con expresiones, captura facial y visemas. |
| Optimization Studio | Analizar y optimizar geometría, texturas y LOD; exportación. |
| Asset Studio | Organizar una biblioteca de recursos de videojuegos. |
| Folder Optimizer | Analizar carpetas, generar planes de organización y recuperar cambios. |
| NPC Drawer | Diseñar mapas espaciales, nodos, rutas, zonas y horarios de NPC. |
| Voice Studio | Preparar síntesis de voz local en CPU y proyectos de diálogo con Pocket TTS. |

El Workspace ofrece búsqueda de estudios, favoritos, recientes, temas, guías iniciales, gestión de proyectos y herramientas de recuperación. El motor visual compartido permite revisión de geometría y vistas. El taller auxiliar EDIE/D’evil se incluye en la versión de referencia; su alcance de publicación está pendiente de autorización y no cuenta como décimo estudio.

## Instalación local (Windows x64)
1. En esta entrega privada, abre la carpeta release_artifacts/Windows/. Cuando se autorice su publicación, esa carpeta se distribuirá aparte en Releases.
2. Extrae todo el ZIP en una carpeta local. Comprueba los hashes de SHA256SUMS.txt si lo necesitas.
3. Conserva juntos `DVisualStudio_Setup.exe` y `DVisualStudio_payload.zip`; abre Setup y sigue los pasos del instalador gráfico.
4. Abre DVisual Studio desde el acceso directo o ejecutable instalado. Lee la bienvenida; F1 o Guía rápida permite consultar las guías de nuevo.
5. Selecciona/prepara Blender, Godot y modelos de IA dentro de los estudios que los necesitan. Voz no incluye los pesos en el instalador. Consulta [instalación y ayuda](SUPPORT.md).

## Sistema y límites
La distribución de referencia es para Windows x64, con CPython 3.11.18 privado, PySide6/Qt 6.8.3 y Tk clásico de recuperación. No se certifican versiones específicas de Windows ni todos los dispositivos. Los perfiles Ligero, Equilibrado y Ultra cambian la UI; Ligero está orientado a equipos de 4 GB, no garantiza ejecutar todos los motores con esa memoria. La captura necesita cámara adecuada y la creación/exportación 3D puede requerir motores externos. El tamaño de la distribución de referencia es aproximadamente 477 MB; espacio final de instalación y requisitos mínimos por estudio pendientes de medición. Guarda copias de los proyectos.

## Repositorio
Abre esta carpeta en GitHub Desktop como repositorio **privado**. El instalador está separado en release_artifacts/, excluido de Git; también se excluyen recursos pendientes de autorización y EDIE hasta decidir su alcance. No fuerces archivos ignorados. Conserva esta distribución completa localmente: un checkout con recursos excluidos no equivale a una instalación completa.

## Desarrollo y publicación
- [Estructura](docs/REPOSITORY_LAYOUT.md) · [Guía de desarrollo](docs/DEVELOPMENT.md) · [Lanzamientos](docs/RELEASE_PROCESS.md).
- [Historial](CHANGELOG.md) · [Contribución](CONTRIBUTING.md) · [Seguridad](SECURITY.md) · [Soporte](SUPPORT.md).
- [Avisos de terceros](THIRD_PARTY_NOTICES.md) · [Atribuciones](ASSET_ATTRIBUTIONS.md) · [SBOM e inventarios](docs/compliance/README.md).

## Licencias
Character y Optimization declaran GPL-3.0-or-later. El resto del código propio no tiene todavía una licencia global validada; las bibliotecas, modelos y arte mantienen los términos que les corresponden. No se aplica una licencia de software al conjunto de los gráficos/sonidos. La inclusión en este borrador no autoriza redistribuir. Véase [decisión de licencia](docs/LICENSE_DECISION.md).
