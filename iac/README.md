# IaC — CloudFormation
- `main.yaml` crea **todo** el entorno serverless: 3 tablas DynamoDB, Lambda de la API, HTTP API,
  Lambda + regla EventBridge del simulador, tema SNS (+ suscripción de correo), 3 alarmas y un dashboard de CloudWatch.
  La EC2 de Jenkins/dashboard se crea desde la consola con el script `ec2-jenkins.sh` como "Datos de usuario"
  (Debian, t3.small, 20 GB, puertos 22/80/8080, perfil LabInstanceProfile): ver `docs/guia-despliegue.md`, pasos previos A y B.
- Convenciones: YAML, Parameters para todo lo variable, Outputs para lo que otras capas consuman (`ApiUrl`).
- **Tags obligatorios** (`Curso: GTN-2026-2`, `Equipo`, `Proyecto`, `Ambiente`): se ponen a nivel de stack en
  `desplegar.sh` (`--tags`), y CloudFormation los propaga a todos los recursos que admiten etiquetas.
- Learner Lab: no se crean roles IAM; las Lambdas usan `LabRole`. Por eso no hace falta `CAPABILITY_NAMED_IAM`.
- Validar antes de cada PR: `cfn-lint iac/main.yaml` (el CI lo corre igual).
- Desplegar: `TOKEN_INGESTA='...' CORREO_ALERTAS='...' bash iac/desplegar.sh`
  (empaqueta las Lambdas, las sube a un bucket de artefactos y ejecuta `aws cloudformation deploy`).
  En despliegues siguientes el token y el correo se pueden omitir: se conservan los valores anteriores.
- Destruir: `aws cloudformation delete-stack --stack-name gtn-pixies`.
  ⚠️ Mientras se acumulan los 7 días de datos **no** se borra el stack (borraría las tablas). La parte
  serverless casi no cuesta estando ociosa; lo que sí se apaga al terminar cada sesión es la EC2 (End Lab).
- Costo estimado del stack: ≈ 1,50 USD/mes (ver `docs/costos.md`).
