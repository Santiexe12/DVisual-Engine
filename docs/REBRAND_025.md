# Actualización a D’Visual Engine — Alpha 0.25

D’Visual Engine es el nuevo nombre público del mismo proyecto (anteriormente D’Visual Studio). Es una suite modular, no un motor de ejecución de videojuegos. La licencia del código propio sigue siendo GPL-3.0-or-later.

## Actualizar el repositorio oficial sin perder su historial

1. En GitHub Desktop, abre el repositorio **existente** Santiexe12/DVisual-Studio y pulsa Fetch origin / Pull origin si corresponde. Comprueba que Alpha 0.24 (commit de referencia comunicado: `5c6a3ae70dfb16cb3986b3d2ebe9d17f7df712de`) está integrado y que no existen cambios locales sin guardar. Si hay cambios posteriores, integra esta actualización sin sobrescribirlos.
2. En GitHub Desktop, Repository → Show in Explorer. Extrae el ZIP en otra carpeta. Copia **el contenido** del directorio DVisual-Engine (incluye .github y .gitignore) dentro de la carpeta real del repositorio y acepta reemplazar lo que coincide. No borres la carpeta `.git`, no inicialices otro repositorio y no utilices force push.
3. Revisa Changes; el ZIP no elimina rutas de la base. Crea un nuevo commit: `Alpha 0.25 - Rebrand to DVisual Engine`. Pulsa Push origin en GitHub Desktop.
4. En GitHub web, dentro del mismo repositorio, abre Settings → General → Repository name, cambia a `DVisual-Engine` y confirma Rename. El cambio de nombre del repositorio existente conserva commits, ramas, etiquetas y releases; GitHub suele redirigir la URL anterior (no crees otro repositorio con el nombre anterior).
5. Verifica History y Releases después del cambio. Si GitHub Desktop no actualiza el remoto automáticamente, Repository → Repository settings → Remote y utiliza https://github.com/Santiexe12/DVisual-Engine.git. No cambies ni vuelvas a publicar los tags antiguos.
6. Crea la etiqueta nueva `v0.25-alpha` sobre el nuevo commit. Publica como pre-release **D’Visual Engine — Alpha 0.25**, manteniendo las releases anteriores. Los instaladores sólo serán distribuibles una vez superadas sus validaciones nativas; este ZIP es código fuente.

## Contratos conservados

- Los nueve estudios, veinte herramientas D’evil, proyectos, formatos y traducciones de Alpha 0.24 siguen presentes.
- Windows: el AppUserModelID `DVisualStudio.Desktop`, ejecutable interno `DVisualStudio.exe`, carpeta de usuario `DVisualDesktop`, nombre del payload y rutas de configuración siguen iguales. La nueva instalación usa `Alpha_0.25_Open` (pública online) o `Alpha_0.25` (build privado). El nuevo instalador se llama `DVisualEngine_Setup.exe`; se conserva el registro del origen para reparar esa versión. El nuevo acceso directo se llama D’Visual Engine. Los accesos de las releases anteriores no se borran; si tenías un anclaje anterior, desánclalo y ancla el nuevo acceso directo tras probarlo.
- Linux: paquete Debian `dvisual-studio`, ID `io.dvisual.Studio`, comando y ruta de instalación no cambian; el nombre en el menú sí cambia. Versión del paquete público `0.25~alpha2`. La primera preparación conserva la política de staging por versión y hash; no modifica proyectos, caché de usuario ni preferencias.
- Los textos históricos de informes, licencias, atribuciones y registros conservan su fecha/nombre original. `docs/SOURCE_SHA256_024.txt` es la huella histórica, no la de esta edición.
- No se agregan dependencias, recursos de Zombodia, modelos, runtimes ni ejecutables al repositorio de fuentes.

Consulta [verificación de esta versión](REBRAND_VERIFICATION_025.md) antes de publicar. El cambio de nombre no es una certificación jurídica ni convierte la Alpha en versión estable.
