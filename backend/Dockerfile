# Build context: the repo root (render.yaml and docker-compose.yml both use it).

# Stage 1: build the frontend (static files only; Node is not in the final image).
FROM node:26.14.0-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: the API, which also serves the built frontend at /.
FROM python:3.11.18-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=web /web/dist ./static
# Non-root user; it owns /app so the local SQLite file can be created.
RUN useradd --uid 10001 --no-create-home appuser && chown -R 10001 /app
USER 10001
EXPOSE 8000
# Python-based check: no curl in the image.
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')"
# Shell form so $PORT (set by Render) expands.
CMD uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'
