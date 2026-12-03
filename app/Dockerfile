FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ .
EXPOSE 8000
# gunicorn en lugar del servidor de desarrollo de Flask.
# Workers con hilos (gthread): los navegadores abren conexiones "de reserva" que no envían nada;
# con workers síncronos esas conexiones bloquean al worker, gunicorn lo mata a los 30 s
# (WORKER TIMEOUT) y el navegador recibe un "Internal Server Error". Con hilos no pasa.
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--worker-class", "gthread", "--workers", "2", "--threads", "8", "--timeout", "30", "app:app"]
