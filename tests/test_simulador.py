"""Pruebas del simulador: datos plausibles y buffer que no pierde lecturas cuando no hay red."""
import os
import random
import sys
from datetime import datetime, timezone

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "simulador"))

import generador  # noqa: E402
import simulador  # noqa: E402


def test_lecturas_en_rangos_validos():
    azar = random.Random(1)
    sensores = generador.cargar_sensores()
    for hora_utc in range(24):
        momento = datetime(2026, 12, 2, hora_utc, 0, tzinfo=timezone.utc)
        for sensor in sensores:
            lectura = generador.lectura(sensor, momento, azar=azar)
            assert 10 <= lectura["temperatura"] <= 35
            assert 20 <= lectura["ruido"] <= 100


def test_forzar_produce_valor_critico():
    sensor = generador.cargar_sensores()[0]
    assert generador.lectura(sensor, forzar="temperatura")["temperatura"] >= 31
    assert generador.lectura(sensor, forzar="ruido")["ruido"] >= 85


def test_extra_sensores_para_escala():
    assert len(generador.cargar_sensores(extra=25)) == 6 + 25


def test_buffer_conserva_lecturas_sin_red(tmp_path, monkeypatch):
    monkeypatch.setattr(simulador, "RUTA_BUFFER", str(tmp_path / "buffer.jsonl"))
    monkeypatch.setattr(simulador, "RUTA_SIN_RED", str(tmp_path / "SIN_RED"))
    (tmp_path / "SIN_RED").write_text("")
    pendientes = [{"sensor_id": "S-A101", "ts": "2026-12-02T10:00:00Z", "temperatura": 22, "ruido": 40}]
    simulador.guardar_buffer(pendientes)

    quedan = simulador.vaciar_buffer("https://api.invalida", "token", pendientes)
    assert quedan == pendientes and simulador.cargar_buffer() == pendientes

    (tmp_path / "SIN_RED").unlink()
    enviados = []
    monkeypatch.setattr(simulador, "llamar_api",
                        lambda url, token, ruta, cuerpo: enviados.extend(cuerpo["lecturas"]) or
                        {"aceptadas": len(cuerpo["lecturas"]), "duplicadas": 0, "rechazadas": []})
    assert simulador.vaciar_buffer("https://api", "token", pendientes) == []
    assert enviados == pendientes and simulador.cargar_buffer() == []
