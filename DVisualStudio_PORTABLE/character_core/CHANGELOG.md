# Cambios
## 0.5.0 — tanda E (API 1.4, proyecto 1.2)
- Materiales, expresión y pose reutilizan cuerpo, esqueleto y ropa (caché por contenido con tamaño máximo).
- Corregido (desde B): la máscara de piel de trajes oficiales se descartaba por contar vértices auxiliares, y la
  piel atravesaba la ropa. Las revisiones ya creadas se arreglan con cualquier cambio nuevo.
- Seguridad: validación única de ZIP, límites configurables, enlaces remotos o externos de glTF/GLB rechazados,
  imágenes externas al modelo no se cargan, rutas ocultas en registros.
- `cache-clean`, `package`, `diagnostics`, `translations`; vistas previas obsoletas se cancelan; DISK_FULL y
  FILE_ACCESS; respaldo de `project.json` al cambiar de formato.
- Recorrido completo, instalador de Linux, CONTRIBUTING, SECURITY e inventario SPDX.
## 0.4.0 — tanda D (API 1.3, proyecto 1.2)
- Auditoría, 5 perfiles, optimización en copia: LOD con morphs transferidos, texturas, atlas, materiales y pesos.
- Exportación GLB, glTF, FBX, OBJ y .blend editable, cada archivo reimportado y comparado; validador de Khronos opcional.
- Las 5 expresiones se exportan como morphs con nombre; clips de prueba por pose; rig.json con equivalencias Mixamo.
- `NOT_IMPLEMENTED_IN_STAGE` ya no lo devuelve ninguna operación.
## 0.3.0 — tanda C (API 1.2, proyecto 1.2)
- Piezas por metadatos propios y, en modelos importados, clasificación con evidencia y corrección manual; regiones.
- Materiales PBR por pieza: 4 con texturas reales y 10 paramétricos incluidos, 10 más a demanda, importación propia.
- Importación de personajes GLB, glTF, FBX y OBJ. Vista previa GLB e imagen.
- `pack-install`: ropa, pelo, ojos y pieles oficiales de MakeHuman, verificados por hash. Cierra lo pendiente de B.
- Corregido: aviso falso de prenda separada cuando la prenda oculta la piel que cubre.
- Cambio visible: las prendas usan ahora el material PBR del núcleo en lugar del de MPFB2; el color se aplica en
  espacio lineal exacto.
## 0.2.0 — tanda B (API 1.1, proyecto 1.1)
- 41 controles (mandíbula, cejas, formas de cabeza, piel), 7 presets, presets en archivo y variación con semilla.
- Estatura en metros; esqueletos `game_engine` y `default` con rig.json; 6 expresiones y 4 poses.
- Catálogo de recursos: ojos CC0 incluidos; importación de .mhclo, paquetes, OBJ, GLB y FBX.
- Ajuste de prendas, diagnóstico de intersección, separación y máscaras defectuosas.
- Los proyectos 1.0 se abren y se convierten al guardar. Nuevos proyectos con esqueleto `game_engine`.
## 0.1.0 — tanda A
- Motor real MPFB2 2.0.18 en Blender; instalación aislada y verificada por huella.
- Proyectos con revisiones atómicas, trabajos cancelables, 31 controles, 5 presets adultos.
- API Python y CLI `character-core` con JSON y eventos JSONL; `doctor`.

## Suite Alpha 0.3 — U1 (22-12-2026)

- Cliente Character con viewport OpenGL embebido, worker Blender residente, buffers evaluados y caché de topología/targets. Macro y edición lineal usan MPFB2; fit MHClO y operaciones de topología variable reutilizan la generación autoritativa.
- Coalescencia latest-wins, borrador separado de la revisión, autosave estable, rebase, barrera para exportar/cerrar/cambiar proyecto, recuperación de errores y vista PNG de compatibilidad automática.
- Materiales, rig, pose, expresión y ropa se reflejan automáticamente; el visor limita texturas de visualización sin alterar la calidad exportada. No se cambió la versión/schemas del núcleo 0.5.0 ni Motion.
- Se mantiene el parche de llaves de ruta Blender 5; PNG sin denoiser cuando Blender está compilado sin OIDN. Pruebas y limitaciones específicas en docs/U1_TEST_REPORT.md.
