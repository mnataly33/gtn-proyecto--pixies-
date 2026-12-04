# 🏷️ [pixies] — Proyecto [sensores ambientales del campus]

| Campo | Valor |
|---|---|
| Proyecto | [sensores ambientales del campus] |
| Integrantes | [Miguel Andrés Motta Alzate 1060266580 - Nataly Londoño Marin 1055755050] |
| URL demo | http://IP-DE-LA-EC2 (cambia en cada sesión del Learner Lab) |
| Costo mensual real | USD 0,50 consumidos en todo el desarrollo (24-nov a 3-dic-2026, crédito del Learner Lab). Objetivo: USD 8/mes; estimado ≈ 5,40/mes con la EC2 apagada fuera de sesión — ver `docs/costos.md` |
| Despliegue | Jenkins (`Jenkinsfile`, se dispara solo al detectar cambios en `main`) o a mano: `TOKEN_INGESTA=... CORREO_ALERTAS=... bash iac/desplegar.sh` |

## 🏗️ Arquitectura
[Diagrama en docs/arquitectura.png — exporta tu diagrama y referéncialo aquí]

```
Sensores (simulador en PC o Lambda programada cada 5 min)
   └─► API Gateway (HTTP API) ─► Lambda "api" ─► DynamoDB (sensores · lecturas · agregados)
                                      ├─► CloudWatch (métricas ─► alarmas) ─► SNS ─► correo
                                      └─► SNS (alerta detallada por sala)
Dashboard (Flask en Docker, EC2) ─► API (GET /salas, /historico, /edificios)
Jenkins (EC2): cfn-lint ─► pruebas ─► CloudFormation ─► docker build ─► docker compose up
```

| Carpeta | Contenido |
|---|---|
| `iac/` | Plantilla CloudFormation (`main.yaml`) y script de despliegue (`desplegar.sh`) |
| `lambda/api/` | Lambda de ingesta y consultas |
| `simulador/` | Simulador de sensores (PC y versión Lambda), catálogo `sensores.json` |
| `app/` | Dashboard de Bienestar (Flask + Docker) |
| `tests/` | Pruebas automáticas (corren en Jenkins) |
| `docs/` | Memoria del proyecto (Word/PDF), decisiones, costos, guía de despliegue, issues de los hitos y diagrama |

## 🔑 Decisiones (resumen — la tabla completa en docs/decisiones.md)
| Decisión | Elegimos | Alternativa descartada | Por qué |
|---|---|---|---|
| Series de tiempo | DynamoDB on-demand + TTL | Timestream, RDS | Costo por uso y Timestream cerrado a clientes nuevos |
| Ingesta | API Gateway HTTP + Lambda | Servidor en EC2 | Pago por petición, escala sola |
| Histórico | Tabla de agregados por sala y hora | Leer lecturas crudas | Consultas de 7 días leen 168 ítems por sala |
| Alertas | Alarma CloudWatch + aviso por sala desde la Lambda, ambos por SNS | Solo una de las dos | Requisito + detalle de qué sala, sin spam |
| Red caída (HU-05) | Buffer en disco + API idempotente | Reintento en memoria | No se pierde ni se duplica nada |

## 💰 Costos
Ver `docs/costos.md` — estimado vs real y optimizaciones aplicadas.

## 🚀 Cómo levantar
Guía completa, con la demostración de cada historia de usuario: [`docs/guia-despliegue.md`](docs/guia-despliegue.md).

1. Pruebas locales: `python -m pip install boto3 "moto[dynamodb,sns]" pytest flask` y `python -m pytest -q tests`
2. AWS: push a `main` → Jenkins despliega todo (o `bash iac/desplegar.sh` desde CloudShell)
3. Simulador desde el PC: `cd simulador` → `python simulador.py --registrar` (ver ayuda con `--help`)
