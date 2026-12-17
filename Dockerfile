# syntax=docker/dockerfile:1

# 1) Interfaz React compilada a ficheros estáticos.
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2) API en Python, que sirve también la interfaz desde la misma dirección.
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY backend/pyproject.toml backend/
COPY backend/src backend/src
RUN pip install ./backend
COPY --from=web /web/dist web/
ENV FINCAS_WEB_DIR=/app/web

RUN useradd --create-home --uid 10001 fincas
USER fincas
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/salud', timeout=2)"]
CMD ["uvicorn", "fincas.api:app", "--host", "0.0.0.0", "--port", "8000"]
