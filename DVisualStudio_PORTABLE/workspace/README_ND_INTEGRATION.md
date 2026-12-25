# Alpha 0.11 — integración de NPC Drawer ND1–ND3
La base de esta entrega es Alpha 0.10.2 W4, no el launcher anterior que contiene la rama de NPC.
- Se añaden los ocho registros en catálogo, launcher, diagnóstico, tema, tarjetas y personalización. El identificador del nuevo estudio es `npc`.
- La migración de preferencias agrega NPC al final del orden LEGO previo, conserva los siete estudios, fondo, transparencia, iconos, música y proyectos.
- El ejecutable Desktop prueba, sin modificar los entornos, DV_NPC_PYTHON, el entorno npc dedicado, los entornos Character/Motion/Animation existentes y su propio intérprete. Precisa Python 3.11+ x64, Tk, NumPy 2.x y Pillow 10.4–13.x. Si no hay entorno compatible, muestra un error con instrucciones; no instala ni descarga. El BAT directo del Drawer conserva la selección de entorno original.
- El motor, editor, adaptador Godot, ejemplos y documentación ND1–ND3 se conservan byte a byte. Solo los dos tests de registro de ND3 cambian a ocho módulos. Sus manifiestos originales documentan la rama histórica.
- Pruebas nuevas/repetidas una vez en Linux: 34 NPC + 11 comprobaciones de workspace, registro, compatibilidad de configuración y dependencias. 4 checks GUI/audio omitidos. Logs ALPHA011_npc.txt y ALPHA011_workspace.txt. No se ejecutó el EXE ni se revalidó la interfaz nativa en Windows o Godot en esta integración. Evidencia de las pruebas de Godot y Tk del autor de ND3 se conserva en npc_drawer/docs/.
- No se introdujo ningún modelo 3D grande ni motor adicional. Los fixtures pequeños procedentes de la rama quedan para reproducir pruebas.
