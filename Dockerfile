FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_API_URL=/api/v1
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    STORAGE_DIR=/data/vault WEB_STATIC_DIR=/app/frontend-dist
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr gosu ca-certificates && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 finpass \
    && mkdir -p /data/vault && chown -R finpass:finpass /data
WORKDIR /app
COPY deploy/supabase-ca.crt /usr/local/share/ca-certificates/supabase-ca.crt
RUN update-ca-certificates
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=frontend-build /build/dist ./frontend-dist
COPY deploy/render-start.sh /usr/local/bin/render-start
RUN chmod 755 /usr/local/bin/render-start
EXPOSE 10000
ENTRYPOINT ["/usr/local/bin/render-start"]
