# Beta 0.31 · Face Map (experimental)

FF1–FF5 añaden anotación RGB reversible, vistas progresivas, ajuste de
rasgos hm08, pistas expresivas y de manos, enlace con Character, Facial
y Animation, muestra sintética y exportación GLB. Consulta
[Face Map](../FACE_MAP.md) y [QA](face-map/QA.md).

## Descarga e instalación
- Windows x64: extraer todo el ZIP y abrir DVisualEngine_Setup.exe.
  Mantener Installer_Files al lado del EXE sin mover su contenido.
  El ejecutable no está firmado.
- Linux amd64: instalar el DEB con el gestor gráfico compatible
  con Ubuntu 24.04 / Mint 22.
- Ambos preparan dependencias de los proveedores originales con comprobación
  de hashes, requieren Internet y al menos 3 GB de espacio libre.
- El ZIP completo tiene ambos instaladores visibles, documentación en Docs/
  y licencias y avisos íntegros en Licenses/. Los paquetes conservan
  los avisos internos y la fuente correspondiente está en este tag.
- La cámara real, las caras reales, los pesos .task, el funcionamiento
  con 4 GB y la instalación nativa de esta Beta siguen pendientes.
  El empaquetado confirma integridad y construcción, no instalación real.

## Build
En Linux x64 con Python 3.11+, GNU binutils, GCC, dpkg-deb y PowerShell:
`python3 desktop_sources/package_beta_031.py dist`.
No contiene runtimes privados, pesos ni material de usuarios.
