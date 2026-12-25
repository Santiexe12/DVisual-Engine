# Estrategia de licencia — decisión pendiente
La distribución Alpha 0.22.3 no tiene licencia global decidida. No se asigna una nueva licencia a ninguna fuente, ni se sustituye LICENSE de Character u Optimization. Este análisis técnico/documental no es un dictamen jurídico; para resolver dudas de titularidad o trabajo combinado, obtener revisión especializada.

## Opción recomendada, condicionada: GPL-3.0-or-later para código propio combinado
- Alinea el código integrado con las declaraciones existentes de Character y Optimization. Permite uso comercial y modificación, con obligaciones de copyleft al distribuir obra cubierta y fuente correspondiente. No hace que los recursos del usuario o del juego deban automáticamente ser GPL.
- Si el titular puede licenciar el código propio y verifica compatibilidad de contribuciones y todos los componentes combinados, puede aprobar esta opción. Definir alcance por archivos y módulos, incluyendo interfaz/visual compartidos y scripts del instalador cuando corresponda.
- Conservar la licencia existente de terceros y sus avisos, elegir la opción aplicable de las dependencias multilicencia, y distribuir los medios de cumplimiento. Los activos y pesos tienen términos propios.
- Inconveniente: redistribuir modificaciones y aplicaciones cubiertas requiere respetar GPL; no se puede ofrecer una build completa cerrada o imponer restricciones contradictorias sin derechos y base suficientes.

## Alternativas
| Estrategia | Ventaja | Riesgo/condición |
|---|---|---|
| GPL-3.0-only para aportes propios | Cohesión GPLv3 | Menor flexibilidad futura; no retirar el «or later» preexistente a terceros. |
| MIT / Apache-2.0 en módulos genuinamente independientes | Reutilización amplia | No autoriza relicenciar código GPL ni convertir un trabajo combinado en MIT/Apache. Apache-2.0 puede ser compatible con GPLv3 en una combinación cubierta, no igual a compatibilidad universal. Delimitar y documentar módulos. |
| Multi-licencia propia / edición comercial separada | Flexibilidad si se poseen todos los derechos | No es solución para dependencias GPL de terceros. Requiere permisos de todos los titulares y análisis por distribución. |
| Sin licencia raíz (estado actual) | Permite preparar y revisar sin adjudicar grant | No constituye proyecto global open source; se mantienen grants existentes por módulo. Mantener privado. |

## Evidencia de integraciones
- Character declara GPL en pyproject y su auditoría indica import de MPFB2 dentro de Blender. Optimization declara GPL por reutilización de helpers Character (audit, shading, optimize, common, parts, rigging, humanoid, naming, export).
- Workspace usa directamente APIs de Character y Optimization para exportación, recuperación y handoffs. Character y Motion utilizan Visual Core; Optimization usa Visual Core, Workspace y EDIE. La evidencia AST se conserva en la auditoría privada, junto a avisos de integraciones dinámicas Motion/Animation descritas por Optimization.
- Estas relaciones contradicen la idea de que solo hay ejecutables completamente independientes; no determinan por sí solas el resultado jurídico. Analizar copias, interfaces, procesos, formatos, build y qué se distribuye como conjunto. GPLv3 §§5–6 distingue agregados de obras combinadas y requiere fuente correspondiente bajo condiciones aplicables. Ver [texto GPLv3](https://opensource.org/license/gpl-3.0) y los textos locales en LICENSES.

## Cómo activar la licencia después de aprobación
1. El titular completa el formulario privado: identificador público, titularidad de aportes y decisiones de alcance.
2. Si aprueba GPL-3.0-or-later para código propio permitido, copiar el texto GPLv3 íntegro existente de LICENSES/GPL-3.txt al LICENSE raíz **solo entonces**; añadir declaración explícita de SPDX-License-Identifier: GPL-3.0-or-later por archivo propio/manifest apropiado, sin reemplazar licencias existentes. Una copia del texto GPLv3 sola no establece la opción “or later”.
3. Crear relación código/activos/documentación y excepciones por rutas (p. ej., CC0 de assets aprobados). No modificar encabezados de terceros. Completar documentos y release notes con titular/fecha reales.
4. Confirmar que el LICENSE raíz describe el alcance y que README, código, fuente correspondiente y avisos están sincronizados. No activar automáticamente ninguna licencia alternativa o comercial.
