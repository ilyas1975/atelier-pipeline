# syntax=docker/dockerfile:1

# --- Stage 1 : builder — installe les dépendances dans un venv isolé ----------
FROM python:3.12.16-slim-trixie AS builder
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# --- Stage 2 : image finale — seulement le venv et le code --------------------
FROM python:3.12.16-slim-trixie
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin worker
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --chown=10001:10001 worker.py .
USER 10001
EXPOSE 9100
# Le worker n'a pas d'API HTTP : on vérifie que son serveur de métriques répond
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:9100/metrics', timeout=2).status == 200 else 1)"]
CMD ["python", "worker.py"]
