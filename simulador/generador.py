"""Genera lecturas realistas de temperatura y ruido para cada sala.

Lo usan tanto el simulador de tu PC (simulador.py) como la Lambda programada
(simulador_nube.py), así los dos producen datos con el mismo comportamiento:

- Temperatura: más fresca de noche, sube por la tarde (pico ~15:00) y con gente en la sala.
- Ruido: bajo de noche, alto en horario de clases; la cafetería se dispara al mediodía.
- Fines de semana: mucha menos ocupación.
- La sala de cómputo A-203 (mala ventilación) se calienta en las tardes y a veces
  supera el umbral de 28 °C; la cafetería supera 70 dB a la hora del almuerzo.
  Así el sistema tiene alertas "naturales" que detectar.
"""
import json
import math
import os
import random
from datetime import datetime, timedelta, timezone

ZONA = timezone(timedelta(hours=-5))  # hora de Colombia
RUTA_SENSORES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sensores.json")

# tipo de sala: (temperatura base °C, calor extra por ocupación, ruido base dB, ruido con gente)
PERFILES = {
    "aula":        (21.0, 2.0, 32, 52),
    "computo":     (22.5, 2.5, 35, 50),
    "biblioteca":  (20.5, 1.0, 28, 40),
    "laboratorio": (21.5, 2.0, 33, 55),
    "cafeteria":   (22.5, 2.5, 38, 62),
}


def cargar_sensores(extra=0):
    """Lee sensores.json y, si se pide, agrega sensores sintéticos para pruebas de escala."""
    with open(RUTA_SENSORES, encoding="utf-8") as archivo:
        sensores = json.load(archivo)
    tipos = list(PERFILES)
    for i in range(extra):
        edificio = f"Bloque X{i // 10 + 1}"
        sala = f"X{i // 10 + 1}-{i % 10 + 1:02d}"
        sensores.append({"sensor_id": f"S-{sala}", "edificio": edificio, "sala": sala,
                         "tipo": tipos[i % len(tipos)], "descripcion": "Sensor sintético (prueba de escala)"})
    return sensores


def ocupacion(hora_local, dia_semana, tipo):
    """0 = vacía, 1 = llena. dia_semana: 0 lunes ... 6 domingo."""
    if tipo == "cafeteria":
        nivel = 0.0
        if 7 <= hora_local < 19:
            nivel = 0.35
        if 12 <= hora_local < 14:
            nivel = 1.0
    elif 7 <= hora_local < 12 or 14 <= hora_local < 18:
        nivel = 0.9
    elif 12 <= hora_local < 14 or 18 <= hora_local < 21:
        nivel = 0.4
    else:
        nivel = 0.0
    if dia_semana == 5:   # sábado
        nivel *= 0.3
    elif dia_semana == 6:  # domingo
        nivel *= 0.05
    return nivel


def lectura(sensor, momento_utc=None, forzar=None, azar=random):
    """Devuelve el dict que se envía a POST /lecturas.

    forzar: None, "temperatura" o "ruido" -> produce un valor crítico (para demostrar la alerta).
    """
    momento_utc = (momento_utc or datetime.now(timezone.utc)).replace(microsecond=0)
    local = momento_utc.astimezone(ZONA)
    hora = local.hour + local.minute / 60
    temp_base, calor_gente, ruido_base, ruido_gente = PERFILES.get(sensor.get("tipo"), PERFILES["aula"])
    gente = ocupacion(hora, local.weekday(), sensor.get("tipo"))

    # Ciclo diario: mínimo ~3:00, máximo ~15:00 (amplitud 2 °C).
    ciclo = -math.cos(2 * math.pi * (hora - 3) / 24)
    temperatura = temp_base + 2.0 * ciclo + calor_gente * gente + azar.gauss(0, 0.4)
    if sensor.get("tipo") == "computo" and 13 <= hora < 18:
        temperatura += 0.8  # equipos encendidos + sol de la tarde

    ruido = ruido_base + (ruido_gente - ruido_base) * gente + azar.gauss(0, 3)
    if sensor.get("tipo") == "cafeteria" and 12 <= hora < 14:
        ruido += 8 + azar.gauss(0, 2)

    if forzar == "temperatura":
        temperatura = 31.0 + azar.random()
    elif forzar == "ruido":
        ruido = 85.0 + azar.random() * 5

    return {
        "sensor_id": sensor["sensor_id"],
        "ts": momento_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "temperatura": round(temperatura, 1),
        "ruido": round(max(20.0, ruido), 1),
    }
