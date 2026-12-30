# Stage 1: Build React + Vite frontend
FROM node:20-slim AS web-builder
WORKDIR /app/web
COPY web/package*.json ./
RUN npm ci --ignore-scripts || npm install --ignore-scripts
COPY web/ ./
RUN npm run build

# Stage 2: Python FastAPI backend serving compiled SPA + SQLite pipeline
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pipeline/ ./pipeline/
COPY api/ ./api/
COPY data/ ./data/
COPY --from=web-builder /app/web/dist ./web/dist

# Ensure SQLite database is freshly built & verified inside the image
RUN python -m pipeline.run --reset --verify-idempotency

EXPOSE 7860
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
