# Atribuciones de recursos — borrador de alcance
Los créditos siguientes proceden de la versión de referencia y sus locks. Mantener separados software, logo, música, modelos, datos de prueba y obras del usuario. La custodia y permisos de recursos pendientes se validan antes de redistribuir.

## Character: recursos con procedencia documentada
| Recurso | Atribución, origen y transformación | Licencia declarada |
|---|---|---|
| Fabric080 (algodón), Fabric069 (vaquero), Fabric019 (lana), Leather030 (cuero) | ambientCG (Lennart Demes), [ambientCG](https://ambientcg.com/), enlaces individuales y huellas en CHARACTER_ASSETS.csv; de 1024 a 512 px, JPEG 88, normales renormalizadas. | CC0-1.0 |
| Ojos low-poly y textura marrón | Data Collection AB, Joel Palmius, Jonas Hauquier según avisos locales; [MakeHuman](https://github.com/makehumancommunity/makehuman), commit a8bc2d54ff0ac92e78ff71431b1023eda42bf482; agrupados sin cambios. | CC0-1.0 según lock |
| Calcetines de prueba | MPFB2 v2.0.18, test/testdata; autor individual no declarado en aviso. | CC0-1.0 según lock |
| GLB de prueba ambiguous/fused/named | Generados mediante make.py a partir de MPFB2 y makehuman_system_assets; autores de recursos según avisos de MakeHuman Community. | CC0-1.0 según lock |

La política oficial de ambientCG declara CC0 para sus materiales. El lock local y material.json aportan huellas que coinciden con el inventario de la entrega (12 mapas ambientCG + 10 archivos Character/MakeHuman). Los bytes de recursos omitidos no se han inspeccionado; antes de autorizar publicación comprobar sus hashes reales y procedencia/revisión. Créditos y fuentes individuales: [CHARACTER_ASSETS.csv](docs/compliance/CHARACTER_ASSETS.csv). Licencia CC0 exacta conservada en LICENSES.

## Modelos y voces opcionales
Kyutai Pocket TTS, [repositorio sin clonación](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning), ficha general CC BY 4.0. Conservar autor Kyutai, enlace [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), revisiones/tamaños/hashes del [catálogo por archivo](docs/compliance/VOICE_MODELS.csv) e indicación de cambios (avisos locales indican adaptación de rutas). Revisar ficha de cada revisión concreta. No se redistribuyen pesos/estados/audio original en el kit.

- Preset Marius: clip Selfie.wav de donantes Unmute; CC0 según aviso local.
- Alba: interpretación de Alba MacKenna, casual.wav; CC BY 4.0 según aviso local.
- Lola: clip Common Voice español identificado por Kyutai; edición/licencia exacta no confirmada. No redistribuir la grabación; validar términos de la revisión del estado oficial.
- No distribuir voces ajenas sin autorización adecuada ni usar para suplantación. No atribuir consentimiento ilimitado por licencia de pesos. No incluir modelos gated o datos biométricos privados.

## Recursos que requieren autorización
Logo y marca de DVisual, fondos/temas, capturas, datos sintéticos NPC, pistas musicales, efectos, scripts y recursos históricos EDIE/Zombodiac. No declarar su licencia por inferencia; el titular debe aprobar cada clase y permiso, o excluir en una distribución funcional auditada. La matriz privada contiene 138 registros de recurso con ruta, tamaño, hash, evidencia y decisión. No publicar la matriz privada ni los medios pendientes. Las fuentes DejaVu requieren comprobar qué archivos se distribuyen y sus términos exactos, no solo el aviso histórico de EDIE.

Los proyectos/recursos importados por usuarios son independientes de los créditos del software. No se presume autorización de redistribución de sus materiales o exportaciones.
