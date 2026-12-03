"""Dashboard de Bienestar universitario (contenedor Docker en la EC2 del proyecto).

No habla con DynamoDB directamente: consulta la API (GET /salas, /historico, /edificios),
así el contenedor no necesita credenciales de AWS. La URL llega en la variable API_URL.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)
API_URL = os.environ.get("API_URL", "").rstrip("/")

ESTADOS = {
    "ok": ("Confortable", "#1f7a3f", "#e3f4e8"),
    "incomodo": ("Incómoda", "#8a5a00", "#fdf1d6"),
    "critico": ("Crítica", "#a1161b", "#fbe0e0"),
    "sin_datos": ("Sin datos", "#555", "#eee"),
}

BASE = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{% if refrescar %}<meta http-equiv="refresh" content="{{ refrescar }}">{% endif %}
<title>Sensores del campus · {{ titulo }}</title>
<style>
  body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#f6f7f9;color:#1c1f24}
  header{background:#123b5d;color:#fff;padding:14px 24px;display:flex;gap:24px;align-items:center;flex-wrap:wrap}
  header h1{font-size:18px;margin:0;margin-right:auto}
  header a{color:#cfe3f5;text-decoration:none;font-weight:600}
  header a.activo{color:#fff;border-bottom:2px solid #fff}
  main{max-width:1100px;margin:0 auto;padding:20px}
  .nota{color:#555;font-size:14px}
  .error{background:#fbe0e0;color:#a1161b;padding:12px 16px;border-radius:8px}
  .rejilla{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px}
  .tarjeta{background:#fff;border-radius:10px;padding:14px 16px;border-left:6px solid;box-shadow:0 1px 3px rgba(0,0,0,.08)}
  .tarjeta h3{margin:0 0 4px;font-size:17px}
  .valor{font-size:26px;font-weight:700;font-variant-numeric:tabular-nums}
  .etiqueta{display:inline-block;padding:2px 8px;border-radius:12px;font-size:12px;font-weight:700}
  table{border-collapse:collapse;width:100%;background:#fff;border-radius:10px;overflow:hidden;font-size:14px}
  th,td{padding:7px 9px;text-align:center;border-bottom:1px solid #eceef1;font-variant-numeric:tabular-nums}
  th{background:#eef2f6} td.izq,th.izq{text-align:left}
  .kpi{font-size:40px;font-weight:800}
</style></head><body>
<header><h1>Sensores ambientales del campus</h1>
  <a href="/" class="{{ 'activo' if pagina=='salas' }}">Ahora</a>
  <a href="/historico" class="{{ 'activo' if pagina=='historico' }}">Histórico por franja</a>
  <a href="/edificios" class="{{ 'activo' if pagina=='edificios' }}">Confort por edificio</a>
</header><main>
{% if error %}<p class="error">{{ error }}</p>{% else %}{{ contenido|safe }}{% endif %}
</main></body></html>"""

SALAS = """
<p class="nota">Último dato de cada sala · se actualiza cada 30 s · umbral crítico:
{{ d.umbrales.temperatura|round(0)|int }} °C o {{ d.umbrales.ruido|round(0)|int }} dB ·
confort: {{ d.confort.temperatura[0]|int }}–{{ d.confort.temperatura[1]|int }} °C y ≤ {{ d.confort.ruido_max|int }} dB</p>
<div class="rejilla">
{% for s in d.salas %}{% set e = estados[s.estado] %}
  <div class="tarjeta" style="border-color:{{ e[1] }}">
    <h3>{{ s.sala }}</h3><div class="nota">{{ s.edificio }} · {{ s.sensor_id }}</div>
    {% if s.temperatura is not none %}
      <div class="valor">{{ '%.1f'|format(s.temperatura) }} °C · {{ '%.0f'|format(s.ruido) }} dB</div>
      <div class="nota">{{ hora(s.ts) }}</div>
    {% endif %}
    <span class="etiqueta" style="color:{{ e[1] }};background:{{ e[2] }}">{{ e[0] }}</span>
  </div>
{% else %}<p>No hay sensores registrados todavía.</p>{% endfor %}
</div>"""

HISTORICO = """
<p class="nota">Promedios de los últimos {{ d.dias }} días por franjas de {{ d.franja_horas }} h (hora local).
Las salas están ordenadas de la menos a la más confortable: ese es el orden sugerido para intervenir.
<a href="?dias=1">1 día</a> · <a href="?dias=7">7 días</a> · <a href="?dias=30">30 días</a></p>
{% set franjas = todas_franjas(d.salas) %}
<table><tr><th class="izq">Sala</th><th>% confort</th><th>Críticas</th>
  {% for f in franjas %}<th>{{ f }} h</th>{% endfor %}</tr>
{% for s in d.salas %}<tr>
  <td class="izq"><b>{{ s.sala }}</b><br><span class="nota">{{ s.edificio }}</span></td>
  <td>{{ s.total.pct_confort if s.total else '—' }}</td>
  <td>{{ s.total.lecturas_criticas if s.total else '—' }}</td>
  {% for f in franjas %}{% set c = celda(s, f) %}
    <td style="background:{{ c.color }}">{% if c.dato %}{{ '%.1f'|format(c.dato.temperatura_prom) }}°<br>{{ '%.0f'|format(c.dato.ruido_prom) }} dB{% endif %}</td>
  {% endfor %}</tr>
{% endfor %}</table>
<p class="nota">Color de cada celda = % de lecturas confortables en esa franja (verde = alto, rojo = bajo).</p>"""

EDIFICIOS = """
<p class="nota">KPI de confort = {{ d.definicion_kpi }}. Últimos {{ d.dias }} días.
<a href="?dias=1">1 día</a> · <a href="?dias=7">7 días</a> · <a href="?dias=30">30 días</a></p>
<div class="rejilla">
{% for e in d.edificios %}{% set c = colores[e.nivel] %}
  <div class="tarjeta" style="border-color:{{ c }}">
    <h3>{{ e.edificio }}</h3>
    <div class="kpi" style="color:{{ c }}">{{ e.kpi_confort if e.kpi_confort is not none else '—' }}{% if e.kpi_confort is not none %}%{% endif %}</div>
    <div class="nota">{{ e.nivel or 'sin datos' }} · {{ e.salas|length }} salas · {{ e.lecturas }} lecturas</div>
    {% if e.lecturas %}<div class="nota">Prom. {{ e.temperatura_prom }} °C · {{ e.ruido_prom }} dB · {{ e.lecturas_criticas }} críticas</div>{% endif %}
  </div>
{% endfor %}</div>"""


def consultar(ruta, parametros=None):
    if not API_URL:
        raise RuntimeError("Falta configurar API_URL (la URL de la API que crea CloudFormation).")
    url = API_URL + ruta + ("?" + urllib.parse.urlencode(parametros) if parametros else "")
    try:
        with urllib.request.urlopen(url, timeout=15) as respuesta:
            return json.loads(respuesta.read().decode("utf-8"))
    except (OSError, ValueError) as error:  # red, timeout, conexión cortada, respuesta no-JSON
        raise RuntimeError(f"No se pudo consultar la API ({url}): {error}. Recarga en unos segundos.")


def hora(ts):
    # ts viene en UTC (…Z); se muestra en hora de Colombia (UTC-5).
    if not ts:
        return ""
    momento = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=-5)))
    return momento.strftime("%d/%m %H:%M")


def color_confort(pct):
    if pct is None:
        return "#fff"
    # de rojo (0 %) a verde (100 %)
    rojo, verde = (251, 224, 224), (220, 242, 226)
    t = max(0.0, min(1.0, pct / 100))
    return "rgb(%d,%d,%d)" % tuple(round(r + (v - r) * t) for r, v in zip(rojo, verde))


def todas_franjas(salas):
    return sorted({f["franja"] for s in salas for f in s["franjas"]})


def celda(sala, franja):
    dato = next((f for f in sala["franjas"] if f["franja"] == franja), None)
    return {"dato": dato, "color": color_confort(dato["pct_confort"]) if dato else "#fff"}


def pagina(nombre, titulo, plantilla, ruta, refrescar=None, parametros=None):
    contexto = {"estados": ESTADOS, "hora": hora, "todas_franjas": todas_franjas, "celda": celda,
                "colores": {"bueno": "#1f7a3f", "regular": "#8a5a00", "malo": "#a1161b", None: "#555"}}
    try:
        datos = consultar(ruta, parametros)
        contenido = render_template_string(plantilla, d=datos, **contexto)
        error = None
    except RuntimeError as problema:
        contenido, error = "", str(problema)
    return render_template_string(BASE, pagina=nombre, titulo=titulo, contenido=contenido,
                                  error=error, refrescar=refrescar)


def _dias():
    try:
        return {"dias": max(1, min(30, int(request.args.get("dias", 7))))}
    except ValueError:
        return {"dias": 7}


@app.get("/")
def salas():
    return pagina("salas", "Ahora", SALAS, "/salas", refrescar=30)


@app.get("/historico")
def historico():
    return pagina("historico", "Histórico", HISTORICO, "/historico", parametros=_dias())


@app.get("/edificios")
def edificios():
    return pagina("edificios", "Edificios", EDIFICIOS, "/edificios", parametros=_dias())


@app.get("/health")
def health():
    return jsonify(status="ok", service="gtn-pixies-dashboard", api_configurada=bool(API_URL))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
