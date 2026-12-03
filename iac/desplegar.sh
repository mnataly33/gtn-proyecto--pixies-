#!/usr/bin/env bash
# Despliega (o actualiza) el stack del proyecto. Lo usa Jenkins y también se puede
# correr a mano desde CloudShell o desde la EC2:
#
#   TOKEN_INGESTA='un-token-largo' CORREO_ALERTAS='tu@correo.com' bash iac/desplegar.sh
#
# Pasos: 1) empaqueta el código de las Lambdas en zips, 2) los sube a un bucket de
# artefactos, 3) ejecuta "aws cloudformation deploy". En despliegues posteriores
# TOKEN_INGESTA y CORREO_ALERTAS se pueden omitir: CloudFormation conserva los valores anteriores.
set -euo pipefail

EQUIPO="${EQUIPO:-pixies}"
STACK="gtn-${EQUIPO}"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

CUENTA="$(aws sts get-caller-identity --query Account --output text)"
BUCKET="gtn-2026-2-${EQUIPO}-artefactos-${CUENTA}"
if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "Creando bucket de artefactos $BUCKET"
  aws s3 mb "s3://$BUCKET"
fi

# Empaqueta una carpeta (solo .py y .json) y la sube con un nombre que depende del contenido:
# si el código no cambió, la clave es la misma y CloudFormation no toca la Lambda.
empaquetar() {
  local carpeta="$1" nombre="$2" hash clave
  hash="$(cd "$RAIZ/$carpeta" && cat $(ls *.py *.json 2>/dev/null | sort) | sha256sum | cut -c1-12)"
  clave="lambda/${nombre}-${hash}.zip"
  (cd "$RAIZ/$carpeta" && python3 -m zipfile -c "$TMP/${nombre}.zip" $(ls *.py *.json 2>/dev/null))
  aws s3 cp --quiet "$TMP/${nombre}.zip" "s3://$BUCKET/$clave"
  echo "$clave"
}

CLAVE_API="$(empaquetar lambda/api api)"
CLAVE_SIM="$(empaquetar simulador simulador)"

PARAMETROS=(
  "NombreEquipo=$EQUIPO"
  "BucketArtefactos=$BUCKET"
  "ClaveCodigoApi=$CLAVE_API"
  "ClaveCodigoSimulador=$CLAVE_SIM"
)
[ -n "${TOKEN_INGESTA:-}" ] && PARAMETROS+=("TokenIngesta=$TOKEN_INGESTA")
[ -n "${CORREO_ALERTAS:-}" ] && PARAMETROS+=("CorreoAlertas=$CORREO_ALERTAS")
[ -n "${SIMULADOR_PROGRAMADO:-}" ] && PARAMETROS+=("SimuladorProgramado=$SIMULADOR_PROGRAMADO")

echo "Desplegando stack $STACK en $AWS_DEFAULT_REGION..."
aws cloudformation deploy \
  --template-file "$RAIZ/iac/main.yaml" \
  --stack-name "$STACK" \
  --parameter-overrides "${PARAMETROS[@]}" \
  --tags Curso=GTN-2026-2 "Equipo=$EQUIPO" Proyecto=sensores-campus Ambiente=lab \
  --no-fail-on-empty-changeset

aws cloudformation describe-stacks --stack-name "$STACK" \
  --query "Stacks[0].Outputs[].[OutputKey,OutputValue]" --output table
