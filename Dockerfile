FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STATIC_DIR=/app/frontend/dist
WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/scopeledger /app/scopeledger
COPY --from=frontend /build/dist /app/frontend/dist
RUN useradd --create-home --uid 10001 scope && mkdir -p /app/data && chown -R scope:scope /app
USER scope
EXPOSE 8000
CMD ["uvicorn","scopeledger.api:app","--host","0.0.0.0","--port","8000"]
