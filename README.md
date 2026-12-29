# D’Visual Engine

**Rama de integración de la Beta.** [Engine Connect](docs/ENGINE_CONNECT.md) y [Production Studio](docs/PRODUCTION_STUDIO.md) están en pruebas. Las descargas públicas siguen en Alpha 0.27.

[![D’Visual Engine — herramientas open source para creadores de videojuegos](docs/assets/github-banner.png)](https://github.com/Santiexe12/DVisual-Engine/releases/tag/v0.27-alpha)

**Suite local modular para crear, preparar y organizar recursos de videojuegos.**

Alpha 0.27 · Unified Workflow · GPL-3.0-or-later · Windows x64 / Linux x64 · [English](README.en.md)

Pulsa **Ctrl+P → Plantilla → Pulso** y elige una carpeta. Selecciona Pulso.npz y pulsa **Ctrl+T** para enviarlo a Animation. El estudio recibe una copia y crea un clip tras confirmar el destino. Cierra el estudio para continuar. Usa **Ctrl+I** o arrastra archivos a Inicio con Qt. Se admiten hasta 128 archivos por lote. Se conservan las revisiones ya registradas si cancelas. Para cambiar el tipo inferido usa Registrar con el tipo explícito.

Selecciona los modelos y pulsa **Ctrl+E**. El último perfil elegido aparece primero. Para Godot 4 copia la carpeta publicada completa dentro de una copia de tu proyecto. Espera a que termine la importación y abre DVisual.tscn. Los GLB y glTF comparten origen. WAV e imágenes generan nodos. Las rutas de paquetes neutrales NPC se transfieren como curvas lineales en metros con Y vertical. Los NPC aparecen como marcadores. La lógica, los horarios y el procesamiento de NPZ quedan a cargo del juego. No se importan escenas TSCN de terceros.

Ahorro reduce el tamaño de los bloques de lectura y pide un hilo a las bibliotecas de cálculo compatibles en los estudios que abras después. Recuperación permite revisar sesiones gestionadas interrumpidas. Solo se recuperan datos ya escritos por el núcleo.

Al iniciar, elige **Amateur** para ver el siguiente paso o **Profesional** para acceder directamente a las herramientas. Cambia de modo en **Ajustes → Modo de interfaz** o desde la barra del estudio. Si cierras el selector inicial, se guarda Amateur. Abre un estudio vacío y pulsa **Probar ejemplo**. Las copias de trabajo de Pulso se guardan en la carpeta Ejemplos de DVisualDesktop. La muestra de movimiento es sintética. Generar voces requiere preparar el motor.

## Descargas · Alpha 0.27

| Plataforma | Archivo | Instalación |
|---|---|---|
| Windows x64 (10/11) | [Instalador ZIP](https://github.com/Santiexe12/DVisual-Engine/releases/download/v0.27-alpha/DVisual-Engine-Alpha-0.27-Windows-x64.zip) | Extrae completo el ZIP y abre `DVisualEngine_Setup.exe`. |
| Linux amd64 (Ubuntu 24.04 / Mint 22.x) | [Instalador DEB](https://github.com/Santiexe12/DVisual-Engine/releases/download/v0.27-alpha/DVisual-Engine-Alpha-0.27-Linux-amd64.deb) | Abre el paquete en el gestor gráfico. |
| Código fuente | [ZIP de fuentes](https://github.com/Santiexe12/DVisual-Engine/releases/download/v0.27-alpha/DVisual-Engine-Alpha-0.27.zip) | Consulta la [guía de desarrollo](docs/DEVELOPMENT.md). |

[Notas de Alpha 0.27](https://github.com/Santiexe12/DVisual-Engine/releases/tag/v0.27-alpha) · [Hoja de ruta](docs/ROADMAP.md) · [Reportar un problema](https://github.com/Santiexe12/DVisual-Engine/issues/new/choose)

> **Pre-release.** Los instaladores son candidatos a pruebas nativas, no versiones estables. Ambos requieren Internet para la preparación inicial; Windows no está firmado digitalmente. Revisa las [verificaciones y límites](docs/REBRAND_VERIFICATION_025.md).

## El proyecto

D’Visual reúne nueve estudios en un espacio de trabajo común. Está pensado para creadores independientes que necesitan preparar personajes, animaciones, recursos y escenas para sus videojuegos. Incluye las utilidades auxiliares D’evil/EDIE, sin publicar el juego Zombodia ni sus recursos.

Antes D’Visual Studio: desde Alpha 0.25 el nombre público es D’Visual Engine. Es una suite de herramientas, no un motor de ejecución de juegos. [Actualización sin perder historial](docs/REBRAND_025.md).

## Estudios
| Estudio | Para qué sirve |
|---|---|
| Character Studio | Crear humanos 3D, ropa y materiales mediante el flujo Blender/MPFB2. |
| Motion Studio | Captura corporal y de manos. |
| Animation Studio | Transferencia, revisión y edición de animaciones. |
| Facial Studio | Expresiones, captura facial y visemas. |
| Optimization Studio | Geometría, texturas, LOD y exportación. |
| Asset Studio | Biblioteca de recursos de videojuegos. |
| Folder Optimizer | Analizar y organizar carpetas con recuperación. |
| NPC Drawer | Mapas espaciales, nodos, rutas, zonas y horarios NPC. |
| Voice Studio | Síntesis local en CPU y diálogos con Pocket TTS. |

El Workspace ofrece búsqueda, favoritos, temas, guías, proyectos y recuperación. El taller D’evil añade utilidades especializadas y adaptadores para proyectos del usuario. No se incluye ningún banco musical ni de efectos de Zombodia.

## Idioma
En **Ajustes → Idioma / Language**, selecciona Español o English. Cierra el estudio activo y las otras ventanas antes de cambiar. El Workspace se reconstruye en el idioma elegido y los estudios abiertos después lo heredan. Los instaladores online permiten elegir idioma antes de su preparación. No se traducen los nombres de archivos, el contenido de proyectos, los códigos de diagnóstico ni el texto de voz. Consulta [internacionalización y límites](docs/I18N.md).

## Instalación
La edición pública **no redistribuye los runtimes de terceros**; la preparación inicial descarga las bibliotecas directamente desde sus proveedores, verifica SHA-256 y las instala en un entorno privado. No necesitas Python global ni comandos manuales. El uso posterior no requiere Internet salvo modelos o motores externos que el usuario decida preparar. Requiere ~460 MB de descargas en Windows y ~573 MB en Linux, más espacio temporal (3 GB libres recomendados). Consulta las notas de la release para saber cuáles instaladores ya fueron validados.

- **Windows:** extrae completo el ZIP del instalador, abre DVisualEngine_Setup.exe y sigue el asistente. Crea accesos de escritorio y menú Inicio. Disponible como candidato hasta verificar en Windows real; no está firmado.
- **Linux:** abre el .deb en el gestor gráfico de Mint 22.x / Ubuntu 24.04 LTS. Busca D’Visual Engine en el menú; la primera apertura prepara el entorno privado. No requiere Python global. Pruebas Linux en usuariospace Ubuntu con X11 virtual; validación completa Cinnamon/GNOME y equipo físico pendiente.
- Para modelos de voz, Blender y Godot, usa las opciones del estudio correspondiente. Las descargas opcionales mantienen sus propias licencias. No se incluyen pesos externos.
- Guarda copias de los proyectos. La UI Ligera apunta a 4 GB RAM; no garantiza ejecutar todos los motores de IA y 3D con 4 GB.

## Desarrollo y contribución
[Arquitectura](docs/REPOSITORY_LAYOUT.md) · [Desarrollo](docs/DEVELOPMENT.md) · [Release](docs/RELEASE_PROCESS.md) · [Contribución](CONTRIBUTING.md) · [Seguridad](SECURITY.md) · [Historial](CHANGELOG.md)

## Licencias
El código propio y los recursos originales de la edición pública tienen licencia [GPL-3.0-or-later](LICENSE); véase el [alcance](LICENSE_SCOPE.md). Los recursos de terceros y bibliotecas conservan sus licencias. [Avisos](THIRD_PARTY_NOTICES.md) · [Atribuciones](ASSET_ATTRIBUTIONS.md) · [Inventario histórico y locks](docs/compliance/README.md).

**Alpha:** software en desarrollo, sin garantía de estabilidad ni de compatibilidad con todos los dispositivos. Los reportes de errores y contribuciones son bienvenidos.
