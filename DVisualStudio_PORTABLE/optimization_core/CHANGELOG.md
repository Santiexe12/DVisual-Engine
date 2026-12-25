# 0.1.0 — Optimization O1 (overlay sobre Alpha 0.4)
- Auditor real GLB/glTF/FBX/OBJ/BLEND, escena y dependencias locales; proyecto versionado con hashes/caché, bloqueo, jobs y recuperación.
- Plan por objeto y perfil, DECIMATE, protección, BVH bidireccional, pesos normalizados y deformación muestreada; morphs conservadores, LOD independientes.
- PNG por área y semántica, mapa ORM seguro, dedupe conservador, presupuestos y advertencias separados.
- Exportación GLB/FBX/OBJ/BLEND protegida con reimportación, contratos rig/morph/clip, manifiestos y CLI.
- Sin interfaz o lotes de O2 y sin cambios en archivos existentes.

# 0.2.0 — Optimization O2 (editor + overlay acumulativo O1/O2)
- Editor Tk en español con panel de activos, presets/plan, protecciones por pieza, controles simples/avanzados y diagnóstico por LOD.
- Visor A/B con contexto y cámara reutilizados, mallas evaluadas por Blender, textura de color base/arcilla/wireframe, caché, 9 poses de clip y 0/100 % morph relativo.
- Ledger de editor independiente; cola serial, escaneo seguro, reintento del trabajo fallido, cancelación y paquetes por activo con guía de integración.
- Motor y contratos O1 conservados. Punto de entrada del worker permite preview; huella de motor cambia una vez frente a O1, editor/caché quedan fuera de futuras huellas de procesamiento.
- Sin modificación de archivos de la base. Ver guía, bookmark O2 e informe de pruebas.
