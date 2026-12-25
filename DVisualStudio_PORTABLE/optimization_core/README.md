# D’Visual Optimization Studio — O1 + O2
Motor local de auditoría, reducción y exportación para D’Visual Studio. **Overlay acumulativo O1 + O2 para Alpha 0.4**, rama independiente: no es una suite Alpha 0.8 completa. Incluye motor, interfaz nativa, visor 3D y lotes.

## Instalar y abrir
1. Conserva una copia de seguridad de DVisual_Studio y tus proyectos. Extrae la carpeta DVisual_Studio del ZIP sobre Alpha 0.4. Solo añade optimization_core y ABRIR_OPTIMIZATION.bat sobre Alpha 0.4; si ya instalaste O1, actualiza exclusivamente estas dos rutas. Verifica MANIFEST_OPTIMIZATION_OVERLAY.json.
2. Cierra Character, Motion y Animation. Abre **ABRIR_OPTIMIZATION.bat** sin argumentos para entrar al editor O2. Con argumentos conserva el CLI O1. Consulta docs/GUIA_O2.md.
3. Usa Python 3.11 (o el venv existente de Motion) y tu Blender 4.2+ ya instalado. No instala ni descarga nada. Si no se detecta Blender, añade `--blender "C:\Program Files\Blender Foundation\Blender 5.0\blender.exe"` antes del subcomando. Linux: desde optimization_core, `PYTHONPATH=src python -m optimization_core --help`. El CLI host usa stdlib; el visor reutiliza Tk, NumPy y OpenGL de Motion/Animation (si faltan, la interfaz informa de la dependencia sin instalarla). En Linux: `PYTHONPATH=src python -m optimization_core.editor.app`. El worker usa NumPy de Blender y helpers de Character/Motion sin modificar sus fuentes.

## Recorrido completo (CMD, desde DVisual_Studio)
Usa una carpeta **nueva** para el proyecto, distinta de la fuente y de la instalación. El nombre de salida puede contener espacios, acentos y llaves.
```bat
ABRIR_OPTIMIZATION.bat --project "C:\DVisual\OptPrueba" init
ABRIR_OPTIMIZATION.bat --project "C:\DVisual\OptPrueba" inspect "C:\Modelos\mi modelo.glb" --out "C:\DVisual\OptPrueba\informe.json"
ABRIR_OPTIMIZATION.bat --project "C:\DVisual\OptPrueba" plan "C:\DVisual\OptPrueba\informe.json" --profile mobile_balanced --out "C:\DVisual\OptPrueba\plan.json"
ABRIR_OPTIMIZATION.bat --project "C:\DVisual\OptPrueba" optimize "C:\DVisual\OptPrueba\informe.json" "C:\DVisual\OptPrueba\plan.json" --out "C:\DVisual\OptPrueba\resultado.json"
```
El comando devuelve un ID de resultado y tabla de metas. Sustituye ID_REAL por ese ID, no por el nombre del modelo:
```bat
ABRIR_OPTIMIZATION.bat --project "C:\DVisual\OptPrueba" validate ID_REAL
ABRIR_OPTIMIZATION.bat --project "C:\DVisual\OptPrueba" export ID_REAL "C:\DVisual\Juego_Exportado" --format glb
```
Exportación en carpeta nueva con GLB por nivel, lod_manifest.json, rig_LODn.json y manifest.json; no activa LOD automáticamente en un motor. `profiles` lista presets; `status` lista referencias guardadas. Ctrl+C cancela y termina solo el proceso propio de Blender; el archivo fuente queda intacto. Si se canceló tras un cierre inesperado, reabre proyecto, vuelve a ejecutar el trabajo; no se presentan staging como resultados. La carpeta jobs contiene logs y journals.

## Elegir destino
| Perfil | Tris conjunto personaje | Largo mapa | Pesos | LOD1/2/3 |
|---|---:|---:|---:|---|
| mobile_light | 15000 | 512 | 4 | 50/25/12,5% |
| mobile_balanced | 30000 | 1024 | 4 | 60/30/15% |
| pc_balanced | 60000 | 2048 | 4 | 60/30/15% |
| pc_high | 120000 | 4096 | 4 (8 opt-in) | 70/40/20% |
| preserve | original | original | original | ninguno |
Los presets son objetivos, no garantía de FPS. Para prop pequeño mobile_light se propone 5000; para edificios/vehículos/escenas no se presupone un límite de personaje. Identifica categoría o ajusta porcentaje. Si el modelo ya está bajo la meta no se amplía. LOD1–3 se comparan contra LOD0 y se generan desde original, no por degradación sucesiva.

Crea un archivo opciones.json si quieres cambiar parámetros (no es código):
```json
{
  "category": "prop",
  "ratio": 0.55,
  "max_texture": 1024,
  "lods": [0.5, 0.25],
  "formats": ["glb"],
  "protect_edges": true
}
```
Agrega `--overrides "C:\DVisual\opciones.json"` al comando plan. Consulta docs/API.md para ajustes por ID, tolerancias y opciones avanzadas. Seleccionar presupuesto más agresivo no fuerza una pieza que el motor protege por calidad.

## Alcance
- GLB y glTF 2 como entrada, FBX, OBJ estático y BLEND editable. GLB de salida preferido; FBX validado con skin/clip compatible; OBJ solo estático sin jerarquía; BLEND derivado con imágenes empaquetadas. PBR/alpha FBX requiere opt-in de pérdida material cuando proceda, con mapas complementarios. FBX con combinación compleja de esqueleto y morph animado no superó la validación: no se publica como listo. Para esa combinación, GLB sí pasó.
- Decimate real y ponderación de protección, pruebas de superficie, UV, normales, contornos y poses; conservar rig/morph/clip es prioritario. Morphs protegidos conservan topología; la reproyección regional general no se implementa de forma insegura. No se remueve piel oculta. No hay atlas genérico, baking PBR, KTX2/Basis ni optimización facial: se informa el motivo, se conserva el material o se bloquea el formato.
- Solo modelos locales confiables. GLTF con URI relativa validada; externa faltante, remota o traversal se bloquea. FBX/BLEND contienen referencias opacas que Blender interpreta: se usan copia local, importación sin búsqueda global FBX, sin autoexec/UI y control posterior de referencias; no es sandbox de archivos maliciosos/Blender. Bibliotecas enlazadas, UDIM/secuencias/películas, modificadores no garantizados y drivers no portables requieren preparación previa o BLEND cuando soportable. 
- O2: editor gráfico y lotes con un único trabajo pesado, comparación A/B sincronizada, malla evaluada, texturas de color base y clips/morphs muestreados. No es render PBR ni reproducción esquelética continua. Ver docs/TEST_REPORT_O2.md. No se probó Windows, Blender 5, un humano de producción ni Godot.
