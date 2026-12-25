# Auditoría de licencias (tandas A–C)
- `workers/blender_entry.py` importa los servicios de MPFB2 (GPL-3.0) dentro de Blender; por ello el
  proyecto completo se publica como **GPL-3.0-or-later**. No se copió código de MPFB2 a este repositorio.
- MPFB2: tag v2.0.18, commit d0a32e57a7f915cb2f2b95410e2117648c7bbb7e, sin cambios locales. Huella del árbol,
  tamaño y origen en upstream.lock.json. Texto original: LICENSES/MPFB2-LICENSE.md.
- Recursos base y objetivos de forma: CC0-1.0 (LICENSES/CC0-1.0-mpfb-assets.md). MPFB2 indica además en su
  licencia las condiciones sobre los resultados generados (sección D).
- No se incluyen recursos de terceros añadidos por usuarios ni paquetes opcionales de MakeHuman.
- Obligación al redistribuir: incluir código fuente, GPL y avisos. Esto no es asesoría legal; revisar antes de
  vender o integrar en un producto cerrado.

## Tanda B
- Catálogo inicial: ojos low-poly de MakeHuman (CC0 declarada en sus cabeceras), sin cambios de contenido.
- `tests/data/socks`: dato de prueba de MPFB2 con cabecera CC0.
- Descartadas: prendas de communityassets-wip (AGPL). No se copió código AGPL; del repositorio de MakeHuman solo
  se tomaron recursos gráficos CC0.
- La importación admite CC0 y CC BY (con autor). NC, ND, GPL/AGPL y sin licencia se rechazan, salvo como recurso
  privado, marcado `redistributable: false`.

## Tanda C
- ambientCG publica sus materiales bajo CC0-1.0 (https://docs.ambientcg.com/license/, consultado el 2026-12-22). Se
  distribuyen 4, reducidos a 512 px; cada `material.json` registra la transformación y los hashes de origen.
- `materials/index.json` fija URL, tamaño y SHA-256 de 10 materiales y del paquete de MakeHuman; no se distribuyen.
- Paquete de MakeHuman: los 55 recursos y las 31 pieles y ojos admitidos declaran CC0 en su propia cabecera. Una piel
  (toon01) se rechaza por no tener textura de color.
- `tests/data/models`: derivados de MPFB2 y de ese paquete (CC0), generados con make.py.
- Un personaje importado se marca `user-private` si no se indica licencia.

## Tanda D
- Cada exportación lleva CREDITS.md y las licencias en export_report.json; avisa de los recursos sin permiso de
  redistribución comprobado.
- glTF-Validator (Khronos, Apache-2.0) y Godot 4.5.1 (MIT) se usaron solo para probar. No se distribuyen.
