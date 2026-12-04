# Costos (FinOps)

**Presupuesto objetivo del enunciado:** USD 8 / mes.

Supuestos: región us-east-1, 6 sensores enviando una lectura cada 5 minutos
(≈ 51 840 lecturas/mes), cada lectura = 3 escrituras en DynamoDB. Precios de lista aproximados,
**sin capa gratuita**; deben verificarse con la AWS Pricing Calculator antes de la entrega.
**Costo real medido:** el panel del Learner Lab registra **0,50 USD consumidos de 50 USD** en todo el desarrollo
(sesiones entre el 24 de noviembre y el 3 de diciembre de 2026: EC2 + Jenkins + pruebas + stack serverless).
El panel se actualiza con algunas horas de retraso. El Learner Lab no desglosa el gasto por servicio, por eso la
columna "Real" solo tiene el total.

| Concepto | Estimado (USD/mes) | Real (USD/mes) | Diferencia y causa |
|---|---|---|---|
| DynamoDB on-demand (~160 000 escrituras + lecturas del dashboard + < 50 MB) | 0,15 | | |
| Lambda (≈ 17 000 invocaciones, 256 MB, < 1 s) | 0,05 | | |
| API Gateway HTTP API (≈ 20 000 peticiones) | 0,02 | | |
| CloudWatch: 3 métricas propias | 0,90 | | |
| CloudWatch: 3 alarmas | 0,30 | | |
| CloudWatch: dashboard (gratis hasta 3 por cuenta) | 0,00 | | |
| CloudWatch Logs (pocos MB, retención 7 días) | 0,05 | | |
| SNS correo (primeros 1 000 correos gratis) | 0,00 | | |
| S3 artefactos (< 1 MB) | 0,01 | | |
| **Subtotal parte serverless** | **≈ 1,50** | | |
| EC2 t3.small (Jenkins + dashboard) **24/7** (730 h × 0,0208) | 15,18 | | |
| EBS gp3 20 GB | 1,60 | | |
| IPv4 pública 24/7 (730 h × 0,005) | 3,65 | | |
| **Total con EC2 24/7** | **≈ 21,90** | | ❌ supera el presupuesto |
| EC2 solo en sesiones de trabajo (≈ 88 h/mes) | 1,83 | | |
| IPv4 solo con la EC2 encendida (88 h) | 0,44 | | |
| **Total con EC2 apagada fuera de sesión** | **≈ 5,40** | | ✅ dentro del presupuesto |
| **Real (todo el desarrollo, ~10 días)** | | **0,50** | Solo se usó durante las sesiones; el lab apaga todo al cerrarlas |

**Optimizaciones aplicadas:**
- Ingesta 100 % serverless y on-demand: sin tráfico, el costo es casi cero.
- TTL en DynamoDB: el almacenamiento no crece mes a mes.
- Tabla de agregados: el dashboard lee pocos ítems por consulta.
- Métricas de CloudWatch sin dimensión por sala: el costo no crece con más salas.
- HTTP API en lugar de REST API.
- Logs con retención de 7 días.
- La EC2 (Jenkins + dashboard) se apaga al terminar cada sesión (End Lab): es la mayor palanca de ahorro.

**Opciones si se necesitara el dashboard 24/7 dentro del presupuesto** (trabajo futuro):
publicar el dashboard como sitio estático en S3 que consulte la API (centavos al mes) y encender
Jenkins solo para desplegar; o usar una instancia más pequeña/ARM (t4g) para el dashboard.
