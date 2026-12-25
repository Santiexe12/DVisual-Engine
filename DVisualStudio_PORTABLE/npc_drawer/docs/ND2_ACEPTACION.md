# ND2 — Registro de aceptación

Fecha: 23 de diciembre de 2026. Base: acumulativo DVisual_Studio_NPC_Drawer_ND1.zip.
SHA256 base: 4ba6acdf117746ee3235634cfa90833db1782cfb98b0e97227c8f294fbd23f4a.
SHA256 payload base: dfc6a1cfb0255bb5633a246b464284e2ebe8ac9ca72764ca1976d111157b44f8.
Alcance: rutas, navegación, behavior, población, reloj/eventos y simulación
local. Sin cambios de otros estudios ni implementación de ND3.

## Pruebas ejecutadas

Entorno Linux x86_64, Python 3.12.16, NumPy 2.3.5. Desde npc_drawer:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v`.

Registro final test-nd2-verified.log: 28 pruebas, 5.187 s, OK.
14 de ND1 y 14 de ND2. Se incluyeron las de ND1 por cambios del contrato común
MapDocument, storage, CLI y export neutral; no se ejecutaron suites de estudios ajenos.

| Bookmark | Evidencia en tests/test_nd2.py | Resultado |
|---|---|---|
| T07 | Edición compartida, historial, split/merge, export CSV/JSON; snap, simplificación y protección de paradas | OK |
| T08 | Radios diferentes, pared y cuello de botella, diagonales, clearance mesh, etiqueta de área, techo | OK |
| T09 | Isla sin acceso, dos pisos, puente/portal, cierre y reapertura, cruce real durante simulación | OK |
| T10 | Población reproducible por cupos, zonas dinámicas, rama ponderada; reimportación y LOD | OK |
| T11 | Medianoche, DSL, prioridad, suspensión y reanudación | OK |
| T12 | Sin acceso y sin teletransporte, unidades sin escala, equidad y capacidad de reserva, interacción real | OK |
| T13 | Seed, snapshot, cancelación, límite de solicitudes y benchmark de agentes completos | OK |
| CLI | Proyecto ND2, rutas/behavior, navegación, población, simulación, neutral, ida y vuelta | OK |

Incidencias detectadas en pruebas: una referencia mutable en el historial
causó un fallo de undo; se corrigió con copias profundas y protección de
transacciones. Una prueba de LOD detectó un índice incorrecto de coordenada Z;
se corrigió y se revalidó. Se conservan logs iniciales y comprobaciones.
La serie final pasó incluyendo las dos correcciones.

## Ejemplo y esquemas

nd2-fixtures-schema.log registra SHA256 de los fixtures y verificación de los
7 JSON Schema; se verificaron instancias dvworld, dvnav, dvbehavior, dvroute
y dvpopulation-template. El proyecto portable almacena cinco superficies.
Dos rutas validadas. simulation-report.json: 2 agentes activos, 10 s simulados,
10 paths OK, 6 llegadas, 1 trayectoria parcial y 1 bloqueo bajo alarma
intencional. Timeline real con cambios de condición y reanudación.

## Benchmark único (no repetido para elegir cifras)

Linux 6.18.64 x86_64, AMD EPYC 9V74, 9 CPU lógicas disponibles, Python 3.12.16,
NumPy 2.3.5. Fixture sintético grid explícito 100 x 40 m, 1 m por celda, 20
carriles, dt 0.1 s, 100 ticks por caso, presupuesto 16 nuevas consultas/tick.
Muestreo RSS de proceso cada 15 ms. Los agentes configurados estuvieron activos
y todos se desplazaron; 0 inactivos, 0 virtualizados, 0 rechazos de cola.
Resultados guardados completos en benchmark-nd2.json y .log.

| Activos / desplazados | p50 ms | p95 ms | máx ms | ticks/s | RSS pico MiB | RSS extra MiB |
|---:|---:|---:|---:|---:|---:|---:|
| 100/100 | 0.911 | 2.066 | 6.176 | 867.50 | 34.37 | 2.71 |
| 500/500 | 6.062 | 9.752 | 18.287 | 151.60 | 38.61 | 4.23 |
| 1000/1000 | 12.487 | 19.614 | 32.708 | 79.27 | 44.48 | 5.88 |

Cola pendiente al final: 0, 5 y 3, respectivamente. No incluye tiempo de
preparación del escenario (registrado aparte). Se cumple el objetivo inicial
500 activos a 10 Hz en este escenario y equipo, no garantía de rendimiento
en otro hardware o mapa. El benchmark precede a las últimas correcciones
de validación de área/behavior y coordenada de virtualización; no se volvió
a ejecutar, conforme al presupuesto. Comando de reproducción:
`PYTHONPATH=src python fixtures/nd2/benchmark.py` (consultar el script antes
de elegir el destino del informe; no sobrescribir el registro oficial).

## Alcance de la validación y pendientes

Los resultados son del motor de datos y simulador, no de jugabilidad, física
del motor final ni validación Windows. La ejecución del instalador Windows
queda pendiente; el paquete conserva el launcher original. El modelado
gráfico, pincel interactivo, vistas, runtime de Godot y otros motores
corresponden a ND3, que no se inició. Vuelo volumétrico completo no se ofrece.
Los resultados de navegación se limitan a geometría explícita y clearance
disponible; no deducen techos ni colisiones de una imagen. La evitación es
aproximada. CSV es una lista básica; JSON es el intercambio completo.
El historial ND1 de pruebas y manifiesto queda preservado como evidencia
histórica, no como manifiesto actual de los archivos modificados en ND2.
