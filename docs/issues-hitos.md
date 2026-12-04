# Issues de los hitos (para crear en GitHub)

Las reglas del curso piden que **cada hito se entregue cerrando su issue**, usando la plantilla
`.github/ISSUE_TEMPLATE/historia-usuario.md`. Abajo está el texto listo de cada issue.

## Cómo crearlos (unos 10 minutos)

1. En GitHub: pestaña **Issues → New issue → Historia de usuario → Get started**.
2. Copia el **Título** y el **Cuerpo** de cada bloque de abajo (el cuerpo ya sigue la plantilla).
3. Pulsa **Submit new issue**.
4. Como el trabajo ya está hecho y fusionado, ciérralo enseguida: escribe un comentario como
   *"Entregado en el PR #3 (y #5). Evidencia en evidencias/…"* y pulsa **Close with comment**.
5. Repite con los 7. Al final, en **Issues → Closed** deben verse todos cerrados.

En adelante, para cambios nuevos: crea el issue primero y escribe `Closes #N` en la descripción del
Pull Request; al hacer merge, GitHub cierra el issue solo.

---

## Hito 1 — Infraestructura base y pipeline CI/CD

**Título:** `Hito 1: Instancia EC2 con Jenkins + Docker y pipeline CI/CD`

**Cuerpo:**
```
**Historia:** Como equipo de desarrollo, quiero un pipeline que valide, pruebe y despliegue cada cambio, para entregar de forma automática y repetible.
**Criterios de aceptación:**
- [x] Dado un merge a main, cuando Jenkins detecta el cambio, entonces ejecuta cfn-lint, pruebas, despliegue del stack, build de la imagen y despliegue del contenedor.
- [x] La EC2 (Debian, t3.small) tiene Jenkins y Docker funcionando, con el perfil LabInstanceProfile.
- [x] Los secretos (token y correo) están como credenciales de Jenkins, no en el repositorio.
**Hito al que pertenece:** Hito 1
**Cómo se demostrará:** Captura del pipeline en verde (evidencias/02-jenkins-pipeline.png). PR #1, #2, #3, #5.
```

## Hito 2 — HU-01 Registro de sensores

**Título:** `HU-01: Registrar un sensor con su ubicación`

**Cuerpo:**
```
**Historia:** Como técnico, quiero registrar un sensor con su ubicación, para saber de dónde viene cada dato.
**Criterios de aceptación:**
- [x] Dado un sensor nuevo, cuando se envía POST /sensores con sensor_id, edificio y sala, entonces queda guardado en la tabla gtn-pixies-sensores.
- [x] Dada una lectura de un sensor no registrado, cuando llega a POST /lecturas, entonces se rechaza con el motivo "sensor no registrado".
- [x] Las escrituras exigen el token x-api-token.
**Hito al que pertenece:** Hito 2
**Cómo se demostrará:** Tabla de sensores en DynamoDB y prueba automática test_hu01_registrar_sensor_y_listarlo. PR #3.
```

## Hito 2 — HU-02 Monitoreo en tiempo casi real

**Título:** `HU-02: Ver temperatura y ruido de cada sala en tiempo casi real`

**Cuerpo:**
```
**Historia:** Como bienestar, quiero ver la temperatura/ruido de cada sala en tiempo casi real, para detectar molestias.
**Criterios de aceptación:**
- [x] Dado que llegan lecturas, cuando abro el dashboard "Ahora", entonces veo el último valor y el estado (confortable, incómoda, crítica, sin datos) de cada sala.
- [x] La página se actualiza sola cada 30 segundos.
- [x] Las lecturas quedan guardadas en DynamoDB.
**Hito al que pertenece:** Hito 2
**Cómo se demostrará:** evidencias/06-dashboard-ahora.png y evidencias/04-dynamodb-lecturas.png. PR #3.
```

## Hito 3 — HU-03 Alertas por umbral

**Título:** `HU-03: Alertas cuando un valor supera el umbral`

**Cuerpo:**
```
**Historia:** Como bienestar, quiero alertas cuando un valor supera el umbral, para actuar rápido.
**Criterios de aceptación:**
- [x] Dada una lectura de 28 °C o más (o 70 dB o más), cuando llega a la API, entonces se envía un correo "ALERTA sala X" con el valor y el umbral.
- [x] Cuando la sala vuelve a valores normales, se envía "Normalizada sala X" (sin repetir alertas mientras dure el problema).
- [x] Las alarmas de CloudWatch (temperatura, ruido, errores) notifican por SNS.
**Hito al que pertenece:** Hito 3
**Cómo se demostrará:** evidencias/07-alerta-simulador.png, 08-alerta-correo.png y 09-alarma-cloudwatch.png. PR #3.
```

## Hito 4 — HU-04 Histórico por franja horaria

**Título:** `HU-04: Histórico por franja horaria`

**Cuerpo:**
```
**Historia:** Como bienestar, quiero el histórico por franja horaria, para priorizar intervenciones.
**Criterios de aceptación:**
- [x] Dado 7 días de datos, cuando abro "Histórico por franja", entonces veo temperatura y ruido promedio por sala en franjas de 2 horas.
- [x] Las salas aparecen ordenadas de la menos a la más confortable.
- [x] Los datos crudos se conservan al menos 7 días (TTL de 30 días).
**Hito al que pertenece:** Hito 4
**Cómo se demostrará:** evidencias/13-historico-franjas.png. PR #3.
```

## Hito 4 — HU-05 Tolerancia a fallas de red

**Título:** `HU-05: El sensor funciona aunque la red falle un rato`

**Cuerpo:**
```
**Historia:** Como técnico, quiero que el sensor funcione aunque la red falle un rato, para no perder datos.
**Criterios de aceptación:**
- [x] Dada una caída de red, cuando el sensor sigue midiendo, entonces guarda las lecturas en un buffer local.
- [x] Cuando vuelve la red, se envían todas las lecturas pendientes, aunque el programa se haya cerrado entretanto.
- [x] Reenviar una lectura no la duplica (la API responde "duplicadas").
**Hito al que pertenece:** Hito 4
**Cómo se demostrará:** evidencias/11-buffer-sin-duplicados.png y 12-buffer-reenvio.png. PR #3.
```

## Hito 5 — Reto extra y documentación

**Título:** `Reto: KPI de confort por edificio + memoria del proyecto`

**Cuerpo:**
```
**Historia:** Como bienestar, quiero un KPI de confort por edificio, para comparar edificios y priorizar.
**Criterios de aceptación:**
- [x] Dado el histórico, cuando abro "Confort por edificio", entonces veo el % de lecturas confortables (20–26 °C y ≤ 55 dB, de 7 a 21 h) y su nivel (bueno, regular, malo).
- [x] La memoria del proyecto, el diagrama de arquitectura, las decisiones y los costos están en docs/.
**Hito al que pertenece:** Hito 5
**Cómo se demostrará:** evidencias/14-kpi-edificios.png y docs/Memoria-Sensores-Campus-pixies.docx.
```
