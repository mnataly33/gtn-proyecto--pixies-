# Guía de despliegue y demostración

Paso a paso para poner a funcionar el proyecto en el AWS Academy Learner Lab y demostrar
cada historia de usuario. Cada paso dice qué captura tomar para `evidencias/` (y para la memoria).

## Arquitectura en una línea

```
Sensores (simulador en PC o Lambda programada)
   └─► API Gateway (HTTP API) ─► Lambda "api" ─► DynamoDB (sensores · lecturas · agregados)
                                      ├─► CloudWatch (métricas EMF ─► alarmas) ─► SNS ─► correo
                                      └─► SNS (alerta detallada por sala)
Dashboard (Flask en Docker, EC2) ─► API Gateway (GET /salas, /historico, /edificios)
Jenkins (EC2): cfn-lint ─► pruebas ─► CloudFormation ─► docker build ─► docker compose up
```

## Paso previo A (una sola vez): crear la EC2 de Jenkins

Solo hace falta si se despliega en una cuenta nueva del Learner Lab (por ejemplo, para reproducir el
proyecto desde cero). En **EC2 → Lanzar instancia**:

| Campo | Valor |
|---|---|
| Nombre | `gtn-jenkins` |
| AMI | **Debian** (la más reciente que ofrezca la consola) |
| Tipo de instancia | **t3.small** (Jenkins necesita ~2 GB de RAM) |
| Par de claves | `vockey` (viene creado en el Learner Lab) |
| Red → grupo de seguridad | Crear uno con reglas de entrada: **SSH 22**, **TCP personalizado 8080** (Jenkins) y **HTTP 80** (dashboard), origen *Anywhere-IPv4* |
| Almacenamiento | **20 GiB gp3** (con 8 GB Jenkins se queda sin disco) |
| Detalles avanzados → Perfil de instancia de IAM | **LabInstanceProfile** (da permisos de AWS a Jenkins) |
| Detalles avanzados → Datos de usuario | pegar el contenido completo de [`iac/ec2-jenkins.sh`](../iac/ec2-jenkins.sh) |

Pulsar **Lanzar instancia** y esperar **unos 8 minutos**: el script instala Docker y Jenkins y reinicia la
instancia una vez al terminar.

## Paso previo B (una sola vez): configurar Jenkins y crear el pipeline

1. Abrir `http://IP-PÚBLICA:8080`. Para la contraseña inicial, conectarse por SSH (en Debian el usuario es
   `admin`; la llave `labsuser.pem` se descarga en el Learner Lab → *AWS Details → Download PEM*):
   ```powershell
   ssh -i labsuser.pem admin@IP-PÚBLICA
   ```
   ```bash
   sudo cat /var/lib/jenkins/secrets/initialAdminPassword
   ```
2. **Install suggested plugins** y crear el usuario administrador.
3. Comprobar en *Administrar Jenkins → Nodos* que el nodo **principal** esté en línea (con espacio de disco
   y temporal de varios GB). Si saliera "fuera de línea" por espacio, ver *Problemas frecuentes* al final.
4. **Nueva Tarea** → nombre `gtn-pixies` → tipo **Pipeline** → en la sección *Pipeline*:
   - Definition: **Pipeline script from SCM**
   - SCM: **Git** · Repository URL: `https://github.com/mnataly33/gtn-proyecto--pixies-.git`
   - Branch Specifier: `*/main` · Script Path: `Jenkinsfile`
   - **Guardar**.
5. Crear las dos credenciales del paso 1 (abajo) antes del primer build.

## 0. Encender el laboratorio

1. Learner Lab → **Start Lab** → esperar el punto verde → **AWS**.
2. EC2 → Instancias → `gtn-jenkins`: copiar la **IPv4 pública nueva** (cambia en cada sesión).
3. Pestaña **Seguridad** de la instancia: confirmar que el **rol de IAM** sea `LabRole`
   (perfil `LabInstanceProfile`). Si no tiene ninguno: *Acciones → Seguridad → Modificar rol de IAM →
   LabInstanceProfile*. Sin esto, Jenkins no puede desplegar nada en AWS.
4. Abrir `http://IP:8080` (Jenkins).

## 1. Crear las dos credenciales en Jenkins (una sola vez)

*Administrar Jenkins → Credentials → System → Global credentials → Add Credentials*, tipo **Secret text**:

| ID | Valor |
|---|---|
| `gtn-token-ingesta` | una clave inventada de 12+ caracteres, p. ej. `pixies-sensores-2026-xyz` (guárdala: el simulador la necesita) |
| `gtn-correo-alertas` | el correo donde quieren recibir las alertas |

Si el plugin *Credentials Binding* no estuviera instalado, viene en "Install suggested plugins".

## 2. Subir el código y ejecutar el pipeline

1. `git add .` → `git commit` → `git push` → Pull Request de `Procesos` a `main` → Merge.
2. Jenkins → `gtn-pixies` → **Construir ahora** (solo la primera vez con este Jenkinsfile: desde ahí Jenkins
   revisa GitHub cada ~5 min y construye solo cuando hay cambios en `main`). Las etapas son:
   Validar IaC → Pruebas → Desplegar infraestructura → Construir imagen → Desplegar.
   La primera vez tarda más (instala awscli, boto3, moto y pytest, y crea el stack, ~3-5 min).
3. Al final de la etapa *Desplegar infraestructura* aparece una tabla con las salidas:
   **ApiUrl** (anótala) y el enlace al dashboard de CloudWatch.
4. **Revisa tu correo**: llega "AWS Notification - Subscription Confirmation". Pulsa *Confirm subscription*.
   Sin esto no llegan las alertas.

📸 Captura: pipeline en verde con las 5 etapas · salidas del stack · CloudFormation → Stacks → `gtn-pixies` en CREATE_COMPLETE.

## 3. Ver datos llegando (HU-01 y HU-02)

La Lambda `gtn-pixies-simulador` arranca sola cada 5 minutos: registra los 6 sensores de
`simulador/sensores.json` y envía una lectura por sensor.

- Abre `http://IP` → pestaña **Ahora**: las 6 salas con temperatura, ruido y estado.
- DynamoDB → Tablas → `gtn-pixies-sensores` → *Explorar elementos*: cada sensor con edificio y sala (HU-01).
- `gtn-pixies-lecturas`: las lecturas crudas.

📸 Captura: dashboard "Ahora" · tabla de sensores · tabla de lecturas.

## 4. Correr el simulador desde tu PC (Windows)

En PowerShell, en la carpeta del repo:

```powershell
cd simulador
$env:API_URL = "https://xxxx.execute-api.us-east-1.amazonaws.com"
$env:TOKEN_INGESTA = "el-mismo-token-de-jenkins"
python simulador.py --intervalo 10
```

(Ctrl+C para detener.) No necesita instalar nada: solo usa la librería estándar de Python.

## 5. Demostrar la alerta (HU-03)

```powershell
python simulador.py --una-vez --forzar temperatura --sala A-101
```

- En segundos llega un correo **"ALERTA sala A-101"** con el motivo (lo envía la Lambda).
- En 1-5 min la alarma **gtn-pixies-temperatura-critica** pasa a *En alarma* y llega otro correo de CloudWatch.
- El dashboard muestra A-101 en rojo ("Crítica").
- Para cerrar el ciclo, manda lecturas normales (`python simulador.py --una-vez`) → correo "Normalizada sala A-101".

También: `--forzar ruido --sala C-001`.

📸 Captura: los correos · CloudWatch → Alarmas en estado "En alarma" · tarjeta roja en el dashboard.

## 6. Demostrar que no se pierden datos (HU-05)

```powershell
python simulador.py --intervalo 10
# en otra ventana de PowerShell, en la carpeta simulador:
New-Item SIN_RED          # "se cae la red": el simulador guarda en buffer_lecturas.jsonl
# esperar ~1 minuto, ver cómo crece el buffer
Remove-Item SIN_RED       # "vuelve la red": se envía todo lo pendiente
```

En la salida se ve `sin conexión ... N lecturas quedan en el buffer` y luego `enviadas N: N nuevas`.
También funciona apagando el Wi-Fi de verdad. Si cierras el simulador con lecturas pendientes,
al volver a abrirlo las reenvía. La API ignora duplicados, así que nada se cuenta dos veces.

📸 Captura: la consola con el buffer creciendo y vaciándose.

## 7. Histórico por franja (HU-04) y KPI por edificio (reto extra)

- `http://IP/historico`: tabla sala × franja de 2 h con temperatura y ruido promedio; el color es el
  % de confort. Las salas están ordenadas de la menos a la más confortable (prioridad de intervención).
- `http://IP/edificios`: KPI de confort por edificio (% de lecturas confortables en horario 7-21 h).

Los 7 días corridos se acumulan solos con la Lambda programada (si la dejan encendida desde hoy).
Si necesitan datos antes, se pueden rellenar (preguntar al profesor si lo acepta y decirlo en la memoria):

```powershell
python simulador.py --historico 7
```

## 8. Prueba de escala ("diseño para escala")

```powershell
python simulador.py --extra-sensores 50 --registrar --una-vez
```

Registra 50 sensores sintéticos en 5 edificios nuevos y envía una ronda. Compara en CloudWatch
(Lambda → Duration) y en el dashboard. Ver `docs/decisiones.md` para el razonamiento de escala.

## 9. Al terminar la sesión

- **End Lab** detiene la EC2 (Jenkins y el dashboard). La parte serverless (API, Lambda, DynamoDB,
  simulador programado) **no** depende de la EC2. Comprueben al volver si siguieron llegando
  lecturas mientras el lab estaba cerrado (tabla de lecturas, columna `ts`): eso dirá si el Learner Lab
  la mantiene activa.
- Para apagar el simulador programado: redeploy con `SIMULADOR_PROGRAMADO=DISABLED`
  o EventBridge → Reglas → `gtn-pixies-simulador-cada-5-min` → Deshabilitar.
- Borrar todo (al final del curso): `aws cloudformation delete-stack --stack-name gtn-pixies`.

## Despliegue manual (sin Jenkins), desde CloudShell

```bash
git clone https://github.com/mnataly33/gtn-proyecto--pixies-.git && cd gtn-proyecto--pixies-
TOKEN_INGESTA='tu-token' CORREO_ALERTAS='tu@correo.com' bash iac/desplegar.sh
```

## Problemas frecuentes

| Síntoma | Causa probable |
|---|---|
| Etapa *Desplegar infraestructura*: `Unable to locate credentials` | la EC2 no tiene `LabInstanceProfile` (paso 0.3) |
| `Could not find credentials entry with ID 'gtn-token-ingesta'` | faltan las credenciales del paso 1 |
| El simulador dice `HTTP 401` | el token del PC no es el mismo que el de Jenkins |
| `sensor ... no registrado` | correr una vez con `--registrar` (o esperar a la Lambda programada) |
| El dashboard dice "Falta configurar API_URL" | el stack no se creó; revisar la etapa de infraestructura |
| No llegan correos | no confirmaron la suscripción (paso 2.4) o están en spam |
| Nodo de Jenkins "fuera de línea": *espacio en disco muy bajo* | el disco quedó en 8 GB: EC2 → Volúmenes → Modificar a 20 GiB y, por SSH, `sudo growpart /dev/nvme0n1 1` y `sudo resize2fs /dev/nvme0n1p1` |
| Nodo "fuera de línea" por *espacio temporal* (~950 MB) | `/tmp` está en RAM: `sudo systemctl mask tmp.mount` y `sudo reboot` (el script `iac/ec2-jenkins.sh` ya lo hace) |
| Jenkins o el dashboard dejan de responder durante un build | memoria llena: el script crea 2 GB de swap; si la EC2 se creó sin él, reiniciar la instancia |
| `http://IP` o `:8080` dan *TIMED_OUT* | falta la regla del puerto en el grupo de seguridad (80 o 8080) |
| Las Lambdas fallan al crearse con un error de rol | se está usando una cuenta que no es del Learner Lab: el rol `LabRole` solo existe ahí |
