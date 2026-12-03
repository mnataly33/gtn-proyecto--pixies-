# Decisiones de arquitectura (Nota 2)

| # | Decisión | Alternativas | Elegida | Por qué | Pilar asociado |
|---|---|---|---|---|---|
| 1 | Almacén de series de tiempo | Amazon Timestream · RDS · DynamoDB | **DynamoDB on-demand** | Timestream LiveAnalytics dejó de aceptar clientes nuevos (anuncio de AWS de 2025, verificar antes de entregar) y RDS cobra por hora aunque no haya tráfico. DynamoDB on-demand cobra por escritura: con 6 sensores cuesta centavos al mes. | Optimización de costos |
| 2 | Cómputo de la ingesta | EC2 con servidor propio · Lambda | **API Gateway (HTTP API) + Lambda** | Solo se paga cuando llega una lectura; escala sola con más sensores; sin servidores que parchear. HTTP API cuesta ~70 % menos que REST API. | Costos / Excelencia operativa |
| 3 | Modelo de datos | Una tabla con todo · tres tablas | **Tres tablas: sensores, lecturas, agregados** | `sensores` guarda la ubicación (HU-01) y el último valor (dashboard en tiempo casi real sin escanear lecturas). `lecturas` guarda el dato crudo con TTL. `agregados` guarda sumas por sala y hora: el histórico de 7 días por sala lee 168 ítems en vez de ~2 000 lecturas. | Eficiencia de rendimiento |
| 4 | Retención | Guardar todo · TTL 7 días · TTL 30 días | **TTL de 30 días** (parámetro, mínimo 7) | Cumple los "7 días corridos" con margen; DynamoDB borra lo viejo gratis, así el costo de almacenamiento no crece. | Costos / Sostenibilidad |
| 5 | Alertas | Solo alarma de CloudWatch · solo SNS desde la Lambda | **Ambas sobre el mismo tema SNS** | La alarma de CloudWatch (requisito) avisa que el campus tiene un valor crítico; la Lambda manda el detalle (qué sala y por qué) y solo cuando la sala **cambia** de estado, para no inundar el correo. | Fiabilidad / Excelencia operativa |
| 6 | Métricas propias | PutMetricData · métrica por sala · EMF | **EMF, 3 métricas sin dimensión por sala** | EMF las saca del log sin llamadas extra. Una métrica por sala costaría 0,30 USD/mes cada una; con 3 métricas globales el costo es fijo aunque crezcan las salas. | Costos |
| 7 | Pérdida de red en el sensor (HU-05) | Reintentar en memoria · buffer en disco | **Buffer en disco + API idempotente** | Las lecturas se escriben primero a `buffer_lecturas.jsonl` y luego se envían; si el programa se cierra no se pierden. La API usa (sensor_id, ts) como clave y una escritura condicional: reenviar no duplica. | Fiabilidad |
| 8 | Seguridad de la ingesta | API abierta · IAM/SigV4 · token compartido | **Token en cabecera `x-api-token`** (parámetro NoEcho) | Simple para un sensor embebido; las lecturas (GET) son públicas porque son datos ambientales del campus. Mejora futura: token por sensor o AWS IoT Core con certificados. | Seguridad |
| 9 | Dashboard | QuickSight · CloudWatch Dashboard · app propia | **Flask en Docker (EC2) + dashboard operativo de CloudWatch** | La app muestra lo que pide Bienestar (sala, franja, edificio); el de CloudWatch sirve a operación (Lambda, errores, umbrales). La app consulta la API, así el contenedor no necesita credenciales de AWS. | Excelencia operativa / Seguridad |
| 10 | Datos de 7 días | Dejar el PC encendido · Lambda programada | **Lambda programada (EventBridge, cada 5 min)** | Acumula datos sin depender del PC ni de la EC2; usa la misma API que un sensor real. | Fiabilidad |
| 11 | Permisos | Crear roles IAM propios | **LabRole / LabInstanceProfile** | Restricción del Learner Lab (no permite crear roles). En una cuenta real se crearía un rol de mínimo privilegio por función. | Seguridad |
| 12 | CI/CD | Despliegue manual · Jenkins | **Jenkins en la EC2 del proyecto** | Requisito del curso. Cada cambio en `main` valida la plantilla (cfn-lint), corre las pruebas, despliega el stack y el dashboard. | Excelencia operativa |
| 13 | Sistema operativo de la EC2 | Amazon Linux 2023 · Debian | **Debian** | Es el que usan las guías del curso. Ajustes necesarios: disco de 20 GB, `/tmp` fuera de la RAM, pip con `--break-system-packages`. | Excelencia operativa |

## Diseño para escala (más sensores)

- **Ingesta**: Lambda y API Gateway escalan solos; el simulador acepta lotes de hasta 100 lecturas por petición.
- **Escrituras**: la clave de `lecturas` es `sensor_id`, así la carga se reparte entre particiones a medida que se agregan sensores.
- **Lecturas del dashboard**: el estado actual sale de `sensores` (un ítem por sensor) y el histórico de `agregados`
  (24 ítems por sala y día), nunca de las lecturas crudas.
- **Costo de métricas y alarmas**: fijo, no crece con las salas (decisión 6).
- **Límites conocidos**: `GET /salas` hace un *scan* de la tabla de sensores (bien hasta miles de sensores);
  el histórico consulta sala por sala (con cientos de salas convendría precalcular por edificio o paginar).
- **Prueba**: `python simulador.py --extra-sensores 50 --registrar --una-vez`.

## Revisión 6 pilares Well-Architected

| Pilar | ¿Cómo lo cumple nuestro diseño? | Riesgo detectado |
|---|---|---|
| Excelencia operativa | Todo en CloudFormation; pipeline Jenkins con lint, pruebas y despliegue; dashboard operativo y logs con retención de 7 días. | Jenkins corre en una sola EC2 cuya IP cambia en cada sesión del lab. |
| Seguridad | Escrituras con token; token como parámetro NoEcho y credencial de Jenkins (no está en el repo); el contenedor no tiene credenciales. | Token compartido por todos los sensores; LabRole tiene más permisos de los necesarios; Jenkins expuesto a internet en el 8080. |
| Fiabilidad | Buffer en disco en el sensor; API idempotente; alarma de errores de la Lambda; servicios gestionados multi-AZ (DynamoDB, Lambda). | Si falla la escritura del agregado después de guardar la lectura, ese dato no entra al histórico. |
| Eficiencia de rendimiento | Agregados por hora para consultas rápidas; serverless escala con la demanda. | Scan de sensores en cada carga del dashboard. |
| Optimización de costos | Todo on-demand; TTL; métricas sin dimensión por sala; HTTP API. Ver `docs/costos.md`. | La EC2 de Jenkins encendida 24/7 es el mayor costo y rompe el presupuesto. |
| Sostenibilidad | Sin servidores ociosos para la ingesta; datos viejos se borran solos. | La EC2 ociosa cuando no se despliega. |
