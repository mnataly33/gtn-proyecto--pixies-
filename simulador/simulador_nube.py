"""Versión del simulador que corre como Lambda, disparada por EventBridge cada 5 minutos.

Sirve para acumular los 7 días de datos sin dejar un PC encendido. Envía las lecturas
por la misma API que usaría un sensor real (POST /lecturas), así se prueba el flujo completo.
"""
import json
import os
import urllib.error
import urllib.request

import generador

API_URL = os.environ.get("API_URL", "")
TOKEN = os.environ.get("TOKEN_INGESTA", "")
_registrados = False  # se registra una vez por arranque en frío de la Lambda


def _post(ruta, cuerpo):
    peticion = urllib.request.Request(
        API_URL.rstrip("/") + ruta,
        data=json.dumps(cuerpo).encode("utf-8"),
        headers={"content-type": "application/json", "x-api-token": TOKEN},
        method="POST",
    )
    with urllib.request.urlopen(peticion, timeout=20) as respuesta:
        return json.loads(respuesta.read().decode("utf-8"))


def handler(event, context):
    global _registrados
    sensores = generador.cargar_sensores()
    if not _registrados:
        for sensor in sensores:
            _post("/sensores", {k: sensor[k] for k in ("sensor_id", "edificio", "sala", "descripcion")})
        _registrados = True
    lecturas = [generador.lectura(sensor) for sensor in sensores]
    resultado = _post("/lecturas", {"lecturas": lecturas})
    print(json.dumps({"enviadas": len(lecturas), "resultado": resultado}, ensure_ascii=False))
    return resultado
