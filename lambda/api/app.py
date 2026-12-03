"""Lambda de la API de sensores ambientales del campus.

Una sola función atiende todas las rutas del API Gateway (HTTP API):

  POST /sensores   registra o actualiza un sensor con su ubicación (HU-01)   [requiere token]
  GET  /sensores   lista los sensores registrados
  POST /lecturas   recibe una lectura o un lote de lecturas (HU-02, HU-05)  [requiere token]
  GET  /salas      último estado de cada sala, en tiempo casi real (HU-02)
  GET  /historico  promedios por franja horaria de los últimos días (HU-04)
  GET  /edificios  KPI de confort por edificio (reto extra)

Por cada lectura nueva se hacen tres escrituras:
  1. tabla de lecturas  -> el dato crudo, con TTL (se borra solo pasados RETENCION_DIAS)
  2. tabla de agregados -> sumas por sala y hora; así el histórico no tiene que leer miles de lecturas
  3. tabla de sensores  -> la última lectura y si la sala está en alerta
"""
import base64
import hmac
import json
import os
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

TABLA_SENSORES = os.environ.get("TABLA_SENSORES", "sensores")
TABLA_LECTURAS = os.environ.get("TABLA_LECTURAS", "lecturas")
TABLA_AGREGADOS = os.environ.get("TABLA_AGREGADOS", "agregados")
TEMA_ALERTAS = os.environ.get("TEMA_ALERTAS", "")
TOKEN_INGESTA = os.environ.get("TOKEN_INGESTA", "")
UMBRAL_TEMPERATURA = float(os.environ.get("UMBRAL_TEMPERATURA", "28"))
UMBRAL_RUIDO = float(os.environ.get("UMBRAL_RUIDO", "70"))
RETENCION_DIAS = int(os.environ.get("RETENCION_DIAS", "30"))
ZONA = timezone(timedelta(hours=int(os.environ.get("OFFSET_HORARIO", "-5"))))  # Colombia, sin horario de verano

# Rango de confort (para el KPI): referencia aproximada para aulas
# (temperatura operativa ~20-26 °C; ruido de fondo recomendable para aulas <= 55 dB).
CONFORT_TEMP_MIN, CONFORT_TEMP_MAX = 20.0, 26.0
CONFORT_RUIDO_MAX = 55.0
# El KPI y el % de confort solo cuentan el horario de uso del campus: una sala vacía
# a las 3 a. m. no debe subir ni bajar el indicador.
HORA_INICIO_USO, HORA_FIN_USO = (int(h) for h in os.environ.get("HORARIO_USO", "7-21").split("-"))

MAX_LOTE = 100               # lecturas por petición
MAX_FUTURO = timedelta(minutes=5)
SIN_DATOS_TRAS = timedelta(minutes=30)
VENTANA_METRICAS = timedelta(minutes=15)  # las lecturas viejas (buffer) no disparan alarmas

_dynamodb = None
_sns = None


def _tablas():
    global _dynamodb
    if _dynamodb is None:
        _dynamodb = boto3.resource("dynamodb")
    return (_dynamodb.Table(TABLA_SENSORES), _dynamodb.Table(TABLA_LECTURAS),
            _dynamodb.Table(TABLA_AGREGADOS))


def _cliente_sns():
    global _sns
    if _sns is None:
        _sns = boto3.client("sns")
    return _sns


class ErrorPeticion(Exception):
    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status


# ------------------------------------------------------------------ utilidades
def _json_default(valor):
    if isinstance(valor, Decimal):
        return int(valor) if valor == valor.to_integral_value() else float(valor)
    raise TypeError(f"No serializable: {type(valor)}")


def respuesta(status, cuerpo):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json; charset=utf-8",
                    "access-control-allow-origin": "*"},
        "body": json.dumps(cuerpo, default=_json_default, ensure_ascii=False),
    }


def _cuerpo(event):
    crudo = event.get("body") or ""
    if event.get("isBase64Encoded"):
        crudo = base64.b64decode(crudo).decode("utf-8")
    try:
        return json.loads(crudo) if crudo else {}
    except json.JSONDecodeError:
        raise ErrorPeticion(400, "El cuerpo no es JSON válido")


def _exigir_token(event):
    cabeceras = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    recibido = cabeceras.get("x-api-token", "")
    if not TOKEN_INGESTA or not hmac.compare_digest(recibido, TOKEN_INGESTA):
        raise ErrorPeticion(401, "Token inválido o ausente (cabecera x-api-token)")


def _parametro(event, nombre, defecto, minimo, maximo):
    valor = (event.get("queryStringParameters") or {}).get(nombre)
    if valor is None:
        return defecto
    try:
        return max(minimo, min(maximo, int(valor)))
    except ValueError:
        raise ErrorPeticion(400, f"El parámetro {nombre} debe ser un entero")


def _ahora():
    return datetime.now(timezone.utc)


def _parsear_ts(texto):
    if not isinstance(texto, str):
        raise ValueError("ts debe ser texto ISO 8601, p. ej. 2026-12-03T14:05:00Z")
    momento = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    if momento.tzinfo is None:
        raise ValueError("ts debe incluir zona horaria (termina en Z)")
    return momento.astimezone(timezone.utc).replace(microsecond=0)


def _iso(momento):
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


def _hora_local(momento):
    """Clave de la tabla de agregados: hora local, p. ej. 2026-12-03T09."""
    return momento.astimezone(ZONA).strftime("%Y-%m-%dT%H")


def _texto(valor, campo, largo=64):
    if not isinstance(valor, str) or not valor.strip() or len(valor) > largo:
        raise ValueError(f"{campo} es obligatorio (texto de máximo {largo} caracteres)")
    return valor.strip()


def _numero(valor, campo, minimo, maximo):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{campo} debe ser numérico")
    if not minimo <= valor <= maximo:
        raise ValueError(f"{campo} fuera de rango ({minimo} a {maximo})")
    return round(float(valor), 2)


def es_critica(temperatura, ruido):
    return temperatura >= UMBRAL_TEMPERATURA or ruido >= UMBRAL_RUIDO


def es_confortable(temperatura, ruido):
    return CONFORT_TEMP_MIN <= temperatura <= CONFORT_TEMP_MAX and ruido <= CONFORT_RUIDO_MAX


# ------------------------------------------------------------------ HU-01: sensores
def registrar_sensor(event):
    _exigir_token(event)
    datos = _cuerpo(event)
    try:
        sensor_id = _texto(datos.get("sensor_id"), "sensor_id")
        edificio = _texto(datos.get("edificio"), "edificio")
        sala = _texto(datos.get("sala"), "sala")
        descripcion = str(datos.get("descripcion", ""))[:200]
    except ValueError as error:
        raise ErrorPeticion(400, str(error))
    sensores, _, _ = _tablas()
    sensores.update_item(
        Key={"sensor_id": sensor_id},
        UpdateExpression="SET edificio = :e, sala = :s, descripcion = :d, "
                         "registrado = if_not_exists(registrado, :r), actualizado = :r",
        ExpressionAttributeValues={":e": edificio, ":s": sala, ":d": descripcion,
                                   ":r": _iso(_ahora())},
    )
    return respuesta(201, {"sensor_id": sensor_id, "edificio": edificio, "sala": sala})


def _todos_los_sensores():
    sensores, _, _ = _tablas()
    items, args = [], {}
    while True:
        pagina = sensores.scan(**args)
        items.extend(pagina.get("Items", []))
        if "LastEvaluatedKey" not in pagina:
            return items
        args["ExclusiveStartKey"] = pagina["LastEvaluatedKey"]


def listar_sensores():
    items = sorted(_todos_los_sensores(), key=lambda s: (s.get("edificio", ""), s.get("sala", "")))
    return respuesta(200, {"sensores": items})


# ------------------------------------------------------------------ HU-02/HU-05: ingesta
def _validar_lectura(lectura, ahora):
    if not isinstance(lectura, dict):
        raise ValueError("cada lectura debe ser un objeto JSON")
    sensor_id = _texto(lectura.get("sensor_id"), "sensor_id")
    momento = _parsear_ts(lectura.get("ts"))
    if momento > ahora + MAX_FUTURO:
        raise ValueError("ts está en el futuro")
    if momento < ahora - timedelta(days=RETENCION_DIAS):
        raise ValueError(f"ts es más antiguo que la retención ({RETENCION_DIAS} días)")
    temperatura = _numero(lectura.get("temperatura"), "temperatura", -20, 60)
    ruido = _numero(lectura.get("ruido"), "ruido", 0, 150)
    return sensor_id, momento, temperatura, ruido


def _guardar_lectura(sensor, momento, temperatura, ruido):
    """Devuelve (nueva, estado_alerta_anterior). nueva=False si la lectura ya existía."""
    sensores, lecturas, agregados = _tablas()
    ts = _iso(momento)
    critica = es_critica(temperatura, ruido)
    t, r = Decimal(str(temperatura)), Decimal(str(ruido))
    try:
        # Idempotencia: si el simulador reenvía su buffer, la misma lectura no se cuenta dos veces.
        lecturas.put_item(
            Item={"sensor_id": sensor["sensor_id"], "ts": ts, "temperatura": t, "ruido": r,
                  "edificio": sensor["edificio"], "sala": sensor["sala"],
                  "expira": int((momento + timedelta(days=RETENCION_DIAS)).timestamp())},
            ConditionExpression="attribute_not_exists(sensor_id)",
        )
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False, None
        raise

    agregados.update_item(
        Key={"sala": sensor["sala"], "hora": _hora_local(momento)},
        UpdateExpression="ADD n :uno, suma_temp :t, suma_ruido :r, n_confort :c, n_criticas :k "
                         "SET edificio = :e, expira = :x",
        ExpressionAttributeValues={
            ":uno": 1, ":t": t, ":r": r,
            ":c": 1 if es_confortable(temperatura, ruido) else 0,
            ":k": 1 if critica else 0,
            ":e": sensor["edificio"],
            ":x": int((momento + timedelta(days=RETENCION_DIAS * 2)).timestamp()),
        },
    )

    try:
        # Solo actualiza el "estado actual" si esta lectura es la más reciente del sensor.
        anterior = sensores.update_item(
            Key={"sensor_id": sensor["sensor_id"]},
            UpdateExpression="SET ultimo_ts = :ts, ultima_temperatura = :t, ultimo_ruido = :r, en_alerta = :k",
            ConditionExpression="attribute_not_exists(ultimo_ts) OR ultimo_ts < :ts",
            ExpressionAttributeValues={":ts": ts, ":t": t, ":r": r, ":k": critica},
            ReturnValues="ALL_OLD",  # estado anterior completo del sensor
        )
        return True, bool(anterior.get("Attributes", {}).get("en_alerta", False))
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return True, None  # lectura vieja (venía del buffer): no cambia el estado actual
        raise


def _notificar(sensor, temperatura, ruido, momento, entra_en_alerta):
    if not TEMA_ALERTAS:
        return
    hora = momento.astimezone(ZONA).strftime("%Y-%m-%d %H:%M")
    if entra_en_alerta:
        motivos = []
        if temperatura >= UMBRAL_TEMPERATURA:
            motivos.append(f"temperatura {temperatura} °C (umbral {UMBRAL_TEMPERATURA:g} °C)")
        if ruido >= UMBRAL_RUIDO:
            motivos.append(f"ruido {ruido} dB (umbral {UMBRAL_RUIDO:g} dB)")
        asunto = f"ALERTA sala {sensor['sala']}"
        mensaje = (f"La sala {sensor['sala']} ({sensor['edificio']}) está en estado crítico.\n"
                   f"Motivo: {', '.join(motivos)}.\nSensor: {sensor['sensor_id']} · Hora: {hora}")
    else:
        asunto = f"Normalizada sala {sensor['sala']}"
        mensaje = (f"La sala {sensor['sala']} ({sensor['edificio']}) volvió a valores normales: "
                   f"{temperatura} °C, {ruido} dB. Hora: {hora}")
    _cliente_sns().publish(TopicArn=TEMA_ALERTAS, Subject=asunto[:100], Message=mensaje)


def _publicar_metricas(temp_max, ruido_max, criticas):
    """Métricas propias en formato EMF: CloudWatch las extrae del log, sin llamadas extra."""
    print(json.dumps({
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": "CampusSensores",
                "Dimensions": [["Campus"]],
                "Metrics": [{"Name": "TemperaturaMax", "Unit": "None"},
                            {"Name": "RuidoMax", "Unit": "None"},
                            {"Name": "LecturasCriticas", "Unit": "Count"}],
            }],
        },
        "Campus": "principal",
        "TemperaturaMax": temp_max,
        "RuidoMax": ruido_max,
        "LecturasCriticas": criticas,
    }))


def recibir_lecturas(event):
    _exigir_token(event)
    datos = _cuerpo(event)
    lote = datos.get("lecturas") if isinstance(datos, dict) and "lecturas" in datos else [datos]
    if not isinstance(lote, list) or not lote:
        raise ErrorPeticion(400, "Envía una lectura o {\"lecturas\": [...]}")
    if len(lote) > MAX_LOTE:
        raise ErrorPeticion(413, f"Máximo {MAX_LOTE} lecturas por petición")

    sensores, _, _ = _tablas()
    cache_sensores = {}
    ahora = _ahora()
    aceptadas, duplicadas, rechazadas = 0, 0, []
    temp_max = ruido_max = None
    criticas = 0

    for indice, lectura in enumerate(lote):
        try:
            sensor_id, momento, temperatura, ruido = _validar_lectura(lectura, ahora)
        except ValueError as error:
            rechazadas.append({"indice": indice, "motivo": str(error)})
            continue
        if sensor_id not in cache_sensores:
            cache_sensores[sensor_id] = sensores.get_item(Key={"sensor_id": sensor_id}).get("Item")
        sensor = cache_sensores[sensor_id]
        if sensor is None:
            rechazadas.append({"indice": indice, "motivo": f"sensor {sensor_id} no registrado"})
            continue

        nueva, estaba_en_alerta = _guardar_lectura(sensor, momento, temperatura, ruido)
        if not nueva:
            duplicadas += 1
            continue
        aceptadas += 1

        if ahora - momento <= VENTANA_METRICAS:
            temp_max = temperatura if temp_max is None else max(temp_max, temperatura)
            ruido_max = ruido if ruido_max is None else max(ruido_max, ruido)
            criticas += 1 if es_critica(temperatura, ruido) else 0
        critica = es_critica(temperatura, ruido)
        if estaba_en_alerta is not None and critica != estaba_en_alerta:
            _notificar(sensor, temperatura, ruido, momento, entra_en_alerta=critica)

    if temp_max is not None:
        _publicar_metricas(temp_max, ruido_max, criticas)
    return respuesta(200, {"aceptadas": aceptadas, "duplicadas": duplicadas, "rechazadas": rechazadas})


# ------------------------------------------------------------------ consultas para el dashboard
def _estado(sensor, ahora):
    if "ultimo_ts" not in sensor:
        return "sin_datos"
    if ahora - _parsear_ts(sensor["ultimo_ts"]) > SIN_DATOS_TRAS:
        return "sin_datos"
    temperatura, ruido = float(sensor["ultima_temperatura"]), float(sensor["ultimo_ruido"])
    if es_critica(temperatura, ruido):
        return "critico"
    if not es_confortable(temperatura, ruido):
        return "incomodo"
    return "ok"


def estado_salas():
    ahora = _ahora()
    salas = []
    for sensor in _todos_los_sensores():
        salas.append({
            "sensor_id": sensor["sensor_id"], "edificio": sensor.get("edificio"), "sala": sensor.get("sala"),
            "temperatura": sensor.get("ultima_temperatura"), "ruido": sensor.get("ultimo_ruido"),
            "ts": sensor.get("ultimo_ts"), "estado": _estado(sensor, ahora),
        })
    salas.sort(key=lambda s: (s["edificio"] or "", s["sala"] or ""))
    return respuesta(200, {
        "generado": _iso(ahora), "salas": salas,
        "umbrales": {"temperatura": UMBRAL_TEMPERATURA, "ruido": UMBRAL_RUIDO},
        "confort": {"temperatura": [CONFORT_TEMP_MIN, CONFORT_TEMP_MAX], "ruido_max": CONFORT_RUIDO_MAX},
    })


def _agregados(dias):
    """Devuelve {sala: (edificio, [items por hora])} de los últimos `dias` días."""
    _, _, agregados = _tablas()
    fin = _ahora()
    desde, hasta = _hora_local(fin - timedelta(days=dias)), _hora_local(fin)
    salas = {}
    for sensor in _todos_los_sensores():
        salas.setdefault(sensor["sala"], sensor["edificio"])
    resultado = {}
    for sala, edificio in salas.items():
        items, args = [], {"KeyConditionExpression": Key("sala").eq(sala) & Key("hora").between(desde, hasta)}
        while True:
            pagina = agregados.query(**args)
            items.extend(pagina.get("Items", []))
            if "LastEvaluatedKey" not in pagina:
                break
            args["ExclusiveStartKey"] = pagina["LastEvaluatedKey"]
        resultado[sala] = (edificio, items)
    return resultado


def _en_horario(item):
    return HORA_INICIO_USO <= int(item["hora"][-2:]) < HORA_FIN_USO


def _resumen(items):
    n = sum(int(i["n"]) for i in items)
    if n == 0:
        return None
    return {
        "lecturas": n,
        "temperatura_prom": round(float(sum(i["suma_temp"] for i in items)) / n, 1),
        "ruido_prom": round(float(sum(i["suma_ruido"] for i in items)) / n, 1),
        "pct_confort": round(100 * sum(int(i.get("n_confort", 0)) for i in items) / n, 1),
        "lecturas_criticas": sum(int(i.get("n_criticas", 0)) for i in items),
    }


def historico(event):
    dias = _parametro(event, "dias", 7, 1, RETENCION_DIAS)
    ancho = _parametro(event, "franja", 2, 1, 6)  # horas por franja
    salas = []
    for sala, (edificio, items) in _agregados(dias).items():
        por_franja = {}
        for item in items:
            hora = int(item["hora"][-2:])
            inicio = hora - hora % ancho
            por_franja.setdefault(inicio, []).append(item)
        franjas = []
        for inicio in sorted(por_franja):
            resumen = _resumen(por_franja[inicio])
            if resumen:
                resumen["franja"] = f"{inicio:02d}-{inicio + ancho:02d}"
                franjas.append(resumen)
        total = _resumen([i for i in items if _en_horario(i)])
        salas.append({"sala": sala, "edificio": edificio, "total": total, "franjas": franjas})
    # Las salas menos confortables primero: es la lista de prioridades para intervenir.
    salas.sort(key=lambda s: s["total"]["pct_confort"] if s["total"] else 101)
    return respuesta(200, {"dias": dias, "franja_horas": ancho, "salas": salas})


def kpi_edificios(event):
    dias = _parametro(event, "dias", 7, 1, RETENCION_DIAS)
    por_edificio = {}
    for sala, (edificio, items) in _agregados(dias).items():
        datos = por_edificio.setdefault(edificio, {"salas": [], "items": []})
        datos["salas"].append(sala)
        datos["items"].extend(i for i in items if _en_horario(i))
    edificios = []
    for edificio, datos in sorted(por_edificio.items()):
        resumen = _resumen(datos["items"]) or {"lecturas": 0, "pct_confort": None}
        kpi = resumen.get("pct_confort")
        nivel = None if kpi is None else ("bueno" if kpi >= 80 else "regular" if kpi >= 60 else "malo")
        edificios.append({"edificio": edificio, "salas": sorted(datos["salas"]), "kpi_confort": kpi,
                          "nivel": nivel, **resumen})
    return respuesta(200, {"dias": dias, "edificios": edificios,
                           "definicion_kpi": "% de lecturas con temperatura entre "
                                             f"{CONFORT_TEMP_MIN:g} y {CONFORT_TEMP_MAX:g} °C y ruido <= {CONFORT_RUIDO_MAX:g} dB, entre las {HORA_INICIO_USO}:00 y las {HORA_FIN_USO}:00"})


# ------------------------------------------------------------------ enrutador
RUTAS = {
    ("POST", "/sensores"): registrar_sensor,
    ("GET", "/sensores"): lambda event: listar_sensores(),
    ("POST", "/lecturas"): recibir_lecturas,
    ("GET", "/salas"): lambda event: estado_salas(),
    ("GET", "/historico"): historico,
    ("GET", "/edificios"): kpi_edificios,
}


def handler(event, context):
    metodo = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    ruta = event.get("rawPath", "/").rstrip("/") or "/"
    accion = RUTAS.get((metodo, ruta))
    if accion is None:
        return respuesta(404, {"error": f"Ruta no encontrada: {metodo} {ruta}",
                               "rutas": [f"{m} {r}" for m, r in RUTAS]})
    try:
        return accion(event)
    except ErrorPeticion as error:
        return respuesta(error.status, {"error": str(error)})
