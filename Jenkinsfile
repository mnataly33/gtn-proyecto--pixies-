// Pipeline del proyecto: valida -> prueba -> despliega la infraestructura (CloudFormation)
// -> construye la imagen del dashboard -> la despliega en esta misma EC2.
//
// Requisitos en Jenkins (Administrar Jenkins -> Credentials -> System -> Global -> Add credentials,
// tipo "Secret text"):
//   gtn-token-ingesta   el token que usan los sensores (mínimo 12 caracteres)
//   gtn-correo-alertas  el correo que recibe las alertas de SNS
// La EC2 debe tener el perfil de IAM LabInstanceProfile (da permisos de AWS a Jenkins).
pipeline {
  agent any
  // Construye solo en cada cambio: Jenkins revisa GitHub cada ~5 min y ejecuta el pipeline
  // cuando hay commits nuevos en main. Se usa sondeo (pollSCM) en vez de webhook porque la IP
  // pública de la EC2 cambia en cada sesión del Learner Lab. El disparador queda registrado
  // después de la primera ejecución manual de esta versión del Jenkinsfile.
  triggers { pollSCM('H/5 * * * *') }
  environment {
    IMAGEN = "gtn-app"
    EQUIPO = "pixies"
    AWS_DEFAULT_REGION = "us-east-1"
  }
  stages {
    stage('Validar IaC') {
      steps {
        // pip instala las herramientas en ~/.local/bin del usuario jenkins, que no está en el PATH
        sh '''
          export PATH="$HOME/.local/bin:$PATH"
          cfn-lint --version || pip3 install --user --break-system-packages cfn-lint
          cfn-lint iac/*.yaml
        '''
      }
    }
    stage('Pruebas') {
      steps {
        sh '''
          export PATH="$HOME/.local/bin:$PATH"
          python3 -c "import boto3, moto, pytest" 2>/dev/null || \
            pip3 install --user --break-system-packages boto3 "moto[dynamodb,sns]" pytest
          python3 -m pytest -q tests
        '''
      }
    }
    stage('Desplegar infraestructura') {
      steps {
        withCredentials([string(credentialsId: 'gtn-token-ingesta', variable: 'TOKEN_INGESTA'),
                         string(credentialsId: 'gtn-correo-alertas', variable: 'CORREO_ALERTAS')]) {
          sh '''
            export PATH="$HOME/.local/bin:$PATH"
            aws --version || pip3 install --user --break-system-packages awscli
            bash iac/desplegar.sh
          '''
        }
      }
    }
    stage('Construir imagen') {
      steps { sh 'docker build -t $IMAGEN app/' }
    }
    stage('Desplegar') {
      steps {
        sh '''
          export PATH="$HOME/.local/bin:$PATH"
          export API_URL="$(aws cloudformation describe-stacks --stack-name gtn-$EQUIPO \
            --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text)"
          echo "API_URL=$API_URL"
          cd app && docker compose up -d --build
        '''
      }
    }
  }
  post {
    success { echo 'Despliegue OK — dashboard en el puerto 80' }
    failure { echo 'Pipeline falló — revisar logs' }
  }
}
