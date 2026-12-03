"""Pruebas de la Lambda de la API contra DynamoDB y SNS simulados (moto). No tocan AWS real.

Ejecutar:  python -m pytest -q tests
"""
import importlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import boto3
import pytest
from moto import mock_aws

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "lambda", "api"))
TOKEN = "token-de-pruebas-123"


def _crear_tablas():
    ddb = boto3.client("dynamodb")
    ddb.create_table(TableName="sensores", BillingMode="PAY_PER_REQUEST",
                     AttributeDefinitions=[{"AttributeName": "sensor_id", "AttributeType": "S"}],
                     KeySchema=[{"AttributeName": "sensor_id", "KeyType": "HASH"}])
    for nombre, pk, sk in (("lecturas", "sensor_id", "ts"), ("agregados", "sala", "hora")):
        ddb.create_table(TableName=nombre, BillingMode="PAY_PER_REQUEST",
                         AttributeDefinitions=[{"AttributeName": pk, "AttributeType": "S"},
                                               {"AttributeName": sk, "AttributeType": "S"}],
                         KeySchema=[{"AttributeName": pk, "KeyType": "HASH"},
                                    {"AttributeName": sk, "KeyType": "RANGE"}])


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "pruebas")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "pruebas")
    with mock_aws():
        _crear_tablas()
        sns = boto3.client("sns")
        tema = sns.create_topic(Name="alertas")["TopicArn"]
        cola = boto3.client("sqs").create_queue(QueueName="correo")["QueueUrl"]
        cola_arn = boto3.client("sqs").get_queue_attributes(
            QueueUrl=cola, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        sns.subscribe(TopicArn=tema, Protocol="sqs", Endpoint=cola_arn)
        monkeypatch.setenv("TEMA_ALERTAS", tema)
        monkeypatch.setenv("TOKEN_INGESTA", TOKEN)
        monkeypatch.setenv("HORARIO_USO", "0-24")  # las pruebas corren a cualquier hora
        import app
        modulo = importlib.reload(app)

        def llamar(metodo, ruta, cuerpo=None, token=TOKEN, query=None):
            evento = {"rawPath": ruta, "requestContext": {"http": {"method": metodo}},
                      "headers": {"x-api-token": token} if token else {},
                      "queryStringParameters": query,
                      "body": json.dumps(cuerpo) if cuerpo is not None else None}
            r = modulo.handler(evento, None)
            return r["statusCode"], json.loads(r["body"])

        def alertas_enviadas():
            mensajes = boto3.client("sqs").receive_message(QueueUrl=cola, MaxNumberOfMessages=10)
            return [json.loads(m["Body"])["Subject"] for m in mensajes.get("Messages", [])]

        llamar.alertas = alertas_enviadas
        yield llamar


def _ts(minutos_atras=0):
    momento = datetime.now(timezone.utc) - timedelta(minutes=minutos_atras)
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


def _registrar(api, sensor_id="S-A101", sala="A-101", edificio="Bloque A"):
    return api("POST", "/sensores", {"sensor_id": sensor_id, "sala": sala, "edificio": edificio})


def test_hu01_registrar_sensor_y_listarlo(api):
    estado, cuerpo = _registrar(api)
    assert estado == 201
    estado, cuerpo = api("GET", "/sensores")
    assert [s["sala"] for s in cuerpo["sensores"]] == ["A-101"]


def test_escrituras_exigen_token(api):
    assert _registrar(api)[0] == 201
    estado, _ = api("POST", "/lecturas", {"sensor_id": "S-A101", "ts": _ts(), "temperatura": 22, "ruido": 40},
                    token="incorrecto")
    assert estado == 401


def test_rechaza_sensor_no_registrado_y_datos_invalidos(api):
    _registrar(api)
    estado, cuerpo = api("POST", "/lecturas", {"lecturas": [
        {"sensor_id": "S-NO-EXISTE", "ts": _ts(), "temperatura": 22, "ruido": 40},
        {"sensor_id": "S-A101", "ts": _ts(), "temperatura": 999, "ruido": 40},
        {"sensor_id": "S-A101", "ts": "ayer", "temperatura": 22, "ruido": 40},
    ]})
    assert estado == 200
    assert cuerpo["aceptadas"] == 0 and len(cuerpo["rechazadas"]) == 3


def test_hu02_estado_actual_de_la_sala(api):
    _registrar(api)
    api("POST", "/lecturas", {"sensor_id": "S-A101", "ts": _ts(2), "temperatura": 23.4, "ruido": 41})
    _, cuerpo = api("GET", "/salas")
    sala = cuerpo["salas"][0]
    assert sala["temperatura"] == 23.4 and sala["estado"] == "ok"


def test_hu05_reenvio_del_buffer_no_duplica(api):
    _registrar(api)
    lote = {"lecturas": [{"sensor_id": "S-A101", "ts": _ts(m), "temperatura": 22, "ruido": 40} for m in (30, 20, 10)]}
    assert api("POST", "/lecturas", lote)[1]["aceptadas"] == 3
    segundo = api("POST", "/lecturas", lote)[1]  # el simulador reenvía lo mismo tras un corte
    assert segundo["aceptadas"] == 0 and segundo["duplicadas"] == 3
    _, historico = api("GET", "/historico", query={"dias": "1"})
    assert historico["salas"][0]["total"]["lecturas"] == 3


def test_hu05_lectura_vieja_no_pisa_el_estado_actual(api):
    _registrar(api)
    api("POST", "/lecturas", {"sensor_id": "S-A101", "ts": _ts(1), "temperatura": 24, "ruido": 45})
    api("POST", "/lecturas", {"sensor_id": "S-A101", "ts": _ts(60), "temperatura": 19, "ruido": 30})
    _, cuerpo = api("GET", "/salas")
    assert cuerpo["salas"][0]["temperatura"] == 24


def test_hu03_alerta_solo_al_cambiar_de_estado(api):
    _registrar(api)
    api("POST", "/lecturas", {"sensor_id": "S-A101", "ts": _ts(3), "temperatura": 31, "ruido": 40})
    api("POST", "/lecturas", {"sensor_id": "S-A101", "ts": _ts(2), "temperatura": 32, "ruido": 40})
    api("POST", "/lecturas", {"sensor_id": "S-A101", "ts": _ts(1), "temperatura": 23, "ruido": 40})
    asuntos = api.alertas()
    assert asuntos == ["ALERTA sala A-101", "Normalizada sala A-101"]  # no repite la alerta


def test_hu04_historico_por_franja_y_kpi_por_edificio(api):
    _registrar(api)
    _registrar(api, "S-B110", "B-110", "Bloque B")
    lecturas = [{"sensor_id": "S-A101", "ts": _ts(m), "temperatura": 23, "ruido": 45} for m in (5, 65, 125)]
    lecturas += [{"sensor_id": "S-B110", "ts": _ts(m), "temperatura": 29, "ruido": 45} for m in (5, 65)]
    api("POST", "/lecturas", {"lecturas": lecturas})

    _, historico = api("GET", "/historico", query={"dias": "1", "franja": "1"})
    assert historico["salas"][0]["sala"] == "B-110"  # la menos confortable va primero
    assert sum(f["lecturas"] for f in historico["salas"][1]["franjas"]) == 3

    _, kpi = api("GET", "/edificios", query={"dias": "1"})
    por_edificio = {e["edificio"]: e for e in kpi["edificios"]}
    assert por_edificio["Bloque A"]["kpi_confort"] == 100.0
    assert por_edificio["Bloque B"]["kpi_confort"] == 0.0 and por_edificio["Bloque B"]["nivel"] == "malo"


def test_ruta_desconocida(api):
    assert api("GET", "/nada")[0] == 404
