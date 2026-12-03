"""Simulador de sensores del campus (se corre desde tu PC, solo usa la librería estándar de Python).

Cada sensor manda una lectura de temperatura y ruido a la API. Si la red falla, las lecturas
se guardan en buffer_lecturas.jsonl y se reenvían en cuanto vuelve la conexión (HU-05).
La API ignora duplicados, así que reenviar nunca cuenta una lectura dos veces.

Ejemplos (PowerShell, dentro de la carpeta simulador):
  $env:API_URL = "https://xxxx.execute-api.us-east-1.amazonaws.com"
  $env:TOKEN_INGESTA = "el-token-del-equipo"

  python simulador.py --registrar                 # HU-01: registra los sensores de sensores.json
  python simulador.py                             # envía una lectura por sensor cada 60 s
  python simulador.py --intervalo 10              # más rápido, para demos
  python simulador.py --una-vez --forzar temperatura --sala A-101   # demuestra la alerta (HU-03)
  python simulador.py --historico 7               # rellena 7 días de datos (cada 15 min)
  python simulador.py --extra-sensores 50 --registrar               # prueba de escala

Para simular que se cae la red: crea un archivo llamado SIN_RED en esta carpeta
(New-Item SIN_RED). Mientras exista, no se envía nada y el buffer crece. Bórralo
(Remove-Item SIN_RED) y verás cómo se vacía el buffer.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import generador

CARPETA = os.path.dirname(os.path.abspath(__file__))
RUTA_BUFFER = os.path.join(CARPETA, "buffer_lecturas.jsonl")
RUTA_SIN_RED = os.path.join(CARPETA, "SIN_RED")
TAMANO_LOTE = 50


class SinRed(Exception):
    pass


class ErrorFatal(Exception):
    pass


def llamar_api(api_url, token, ruta, cuerpo):
    if os.path.exists(RUTA_SIN_RED):
        raise SinRed("archivo SIN_RED presente (caída de red simulada)")
    peticion = urllib.request.Request(
        api_url.rstrip("/") + ruta,
        data=json.dumps(cuerpo).encode("utf-8"),
        headers={"content-type": "application/json", "x-api-token": token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(peticion, timeout=10) as respuesta:
            return json.loads(respuesta.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detalle = error.read().decode("utf-8", "replace")
        if error.code in (400, 401, 403, 404, 413):
            raise ErrorFatal(f"HTTP {error.code}: {detalle}")
        raise SinRed(f"HTTP {error.code}: {detalle}")  # 5xx / throttling: reintentar luego
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
        raise SinRed(str(error))


# ------------------------------------------------------------------ buffer persistente
def cargar_buffer():
    if not os.path.exists(RUTA_BUFFER):
        return []
    with open(RUTA_BUFFER, encoding="utf-8") as archivo:
        return [json.loads(linea) for linea in archivo if linea.strip()]


def guardar_buffer(pendientes):
    temporal = RUTA_BUFFER + ".tmp"
    with open(temporal, "w", encoding="utf-8") as archivo:
        for lectura in pendientes:
            archivo.write(json.dumps(lectura) + "\n")
    os.replace(temporal, RUTA_BUFFER)  # escritura atómica: un corte no deja el archivo a medias


def vaciar_buffer(api_url, token, pendientes):
    """Envía las lecturas pendientes por lotes. Devuelve las que siguen pendientes."""
    while pendientes:
        lote = pendientes[:TAMANO_LOTE]
        try:
            resultado = llamar_api(api_url, token, "/lecturas", {"lecturas": lote})
        except SinRed as error:
            print(f"  ! sin conexión ({error}); {len(pendientes)} lecturas quedan en el buffer")
            return pendientes
        for rechazo in resultado.get("rechazadas", []):
            print(f"  ! lectura descartada por la API: {rechazo['motivo']}")
        print(f"  -> enviadas {len(lote)}: {resultado.get('aceptadas', 0)} nuevas, "
              f"{resultado.get('duplicadas', 0)} duplicadas, {len(resultado.get('rechazadas', []))} rechazadas")
        pendientes = pendientes[TAMANO_LOTE:]
        guardar_buffer(pendientes)
    return pendientes


# ------------------------------------------------------------------ modos
def registrar(api_url, token, sensores):
    for sensor in sensores:
        datos = {k: sensor[k] for k in ("sensor_id", "edificio", "sala", "descripcion") if k in sensor}
        llamar_api(api_url, token, "/sensores", datos)
        print(f"registrado {sensor['sensor_id']} -> {sensor['edificio']} / {sensor['sala']}")


def historico(api_url, token, sensores, dias, paso_min):
    ahora = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    momento = ahora - timedelta(days=dias)
    lecturas = []
    while momento <= ahora:
        lecturas.extend(generador.lectura(s, momento) for s in sensores)
        momento += timedelta(minutes=paso_min)
    print(f"Generadas {len(lecturas)} lecturas de {dias} días (cada {paso_min} min, {len(sensores)} sensores)")
    pendientes = cargar_buffer() + lecturas
    guardar_buffer(pendientes)
    pendientes = vaciar_buffer(api_url, token, pendientes)
    print("Listo." if not pendientes else f"Quedaron {len(pendientes)} en el buffer; vuelve a ejecutar para reenviarlas.")


def continuo(api_url, token, sensores, intervalo, una_vez, forzar, sala):
    pendientes = cargar_buffer()
    if pendientes:
        print(f"Hay {len(pendientes)} lecturas pendientes de una ejecución anterior.")
    while True:
        for sensor in sensores:
            critico = forzar if (forzar and (sala is None or sensor["sala"] == sala)) else None
            lectura = generador.lectura(sensor, forzar=critico)
            pendientes.append(lectura)
            print(f"{lectura['ts']} {sensor['sala']:>7}: {lectura['temperatura']:5.1f} °C  {lectura['ruido']:5.1f} dB"
                  + ("  <- forzada" if critico else ""))
        guardar_buffer(pendientes)  # primero al disco, después a la red: así no se pierde nada
        pendientes = vaciar_buffer(api_url, token, pendientes)
        if una_vez:
            return
        time.sleep(intervalo)


def main():
    parser = argparse.ArgumentParser(description="Simulador de sensores ambientales del campus")
    parser.add_argument("--api", default=os.environ.get("API_URL"), help="URL de la API (o variable API_URL)")
    parser.add_argument("--token", default=os.environ.get("TOKEN_INGESTA"), help="token (o variable TOKEN_INGESTA)")
    parser.add_argument("--registrar", action="store_true", help="registra los sensores antes de empezar")
    parser.add_argument("--intervalo", type=int, default=60, help="segundos entre lecturas (por defecto 60)")
    parser.add_argument("--una-vez", action="store_true", help="envía una sola ronda y termina")
    parser.add_argument("--forzar", choices=["temperatura", "ruido"], help="manda un valor crítico")
    parser.add_argument("--sala", help="con --forzar: solo esa sala (p. ej. A-101)")
    parser.add_argument("--historico", type=int, metavar="DIAS", help="rellena DIAS días hacia atrás y termina")
    parser.add_argument("--paso-min", type=int, default=15, help="con --historico: minutos entre lecturas")
    parser.add_argument("--extra-sensores", type=int, default=0, help="agrega N sensores sintéticos (escala)")
    args = parser.parse_args()

    if not args.api or not args.token:
        parser.error("falta la URL de la API o el token (usa --api/--token o las variables API_URL/TOKEN_INGESTA)")
    sensores = generador.cargar_sensores(args.extra_sensores)
    if args.sala and args.sala not in {s["sala"] for s in sensores}:
        parser.error(f"la sala {args.sala} no está en sensores.json")

    try:
        if args.registrar:
            registrar(args.api, args.token, sensores)
        if args.historico:
            historico(args.api, args.token, sensores, args.historico, args.paso_min)
        else:
            continuo(args.api, args.token, sensores, args.intervalo, args.una_vez, args.forzar, args.sala)
    except ErrorFatal as error:
        sys.exit(f"Error de la API (no se reintenta): {error}")
    except SinRed as error:
        sys.exit(f"Sin conexión con la API: {error}")
    except KeyboardInterrupt:
        print("\nDetenido. Las lecturas no enviadas siguen en buffer_lecturas.jsonl.")


if __name__ == "__main__":
    main()
