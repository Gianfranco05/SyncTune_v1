# Imagen para publicar la app (docs/DEPLOY.md): un solo servicio, el backend
# sirve también el frontend. Para desarrollo local está docker-compose.yml.

FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Vacía: la página le habla al mismo servidor que la entregó.
ENV VITE_API_BASE_URL=
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=frontend /frontend/dist ./static
ENV STATIC_DIR=/app/static
RUN useradd --system --no-create-home synctune
USER synctune
EXPOSE 8000

# Un solo worker, a propósito: las barras de avance y los bloqueos de
# operaciones en curso viven en la memoria del proceso. El puerto solo es
# alcanzable a través del proxy del hosting, por eso se confía en sus
# encabezados X-Forwarded-*.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips '*'"]
