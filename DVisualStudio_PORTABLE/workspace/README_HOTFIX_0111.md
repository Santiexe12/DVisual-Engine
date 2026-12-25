# Alpha 0.11.1 — reparación
El registro entregado corresponde a Folder Optimizer de Alpha 0.10.1, no al editor NPC.
Se corrige el atributo FileRecord.inode inexistente a inode_or_file_id en la selección.
Para NPC se conservan el motor y editor ND3; el arranque registra intérpretes candidatos,
errores de importación y códigos de salida en %LOCALAPPDATA%/DVisualDesktop/logs/npc-startup.log.
El BAT directo sin argumentos usa el mismo detector que Desktop; si falla el proceso, pausa.
Se mantiene la política de no descargar dependencias. Requiere Python >=3.11 x64 con
Tk, NumPy 2.x y Pillow 10.4–13.x.
Las tres pruebas dirigidas (selección con FileRecord real, fallo de dependencia registrado
y probe real con dependencias) pasaron en Linux. Sin ejecución Windows. La causa exacta
del cierre de Drawer en el PC sigue pendiente del nuevo registro.
