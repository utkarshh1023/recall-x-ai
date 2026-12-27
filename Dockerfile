# One file, three images. The build context is the repository root.
#   web         Caddy with the interface           docker compose uses it
#   backend     API, worker and migrations         docker compose uses it
#   all-in-one  everything in one container        the default: Render, Railway, any host that runs a Dockerfile
FROM node:22-alpine AS interface
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend .
RUN npm run build

FROM caddy:2-alpine AS web
COPY infrastructure/Caddyfile /etc/caddy/Caddyfile
COPY --from=interface /app/dist /srv

FROM python:3.12-slim-bookworm AS backend
# cpu: small image. gpu: keep the CUDA libraries that the default PyTorch wheel brings.
ARG TORCH=cpu
# MALLOC_ARENA_MAX: many threads otherwise keep memory that they no longer need.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 MALLOC_ARENA_MAX=2 \
    HF_HOME=/models/huggingface SPEECH_MODEL_DIR=/models/speech DATA_DIR=/data
WORKDIR /srv/recallx
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/requirements.txt
RUN if [ "$TORCH" = "cpu" ]; then \
      pip install "$(grep -oE '^torch==[0-9.]+' backend/requirements.txt)" --index-url https://download.pytorch.org/whl/cpu && \
      grep -vE '^(torch|nvidia-|cuda-|triton)' backend/requirements.txt > /tmp/requirements.txt; \
    else cp backend/requirements.txt /tmp/requirements.txt; fi && pip install -r /tmp/requirements.txt
RUN useradd --create-home --uid 10001 recallx && mkdir -p /data /models && chown -R recallx /data /models
# The search models are part of the image, so the first question is fast and a restart needs no download.
USER recallx
RUN python -c "from huggingface_hub import snapshot_download as get; [get(m, ignore_patterns=['*.onnx', '*.bin', '*.ot', '*.h5', '*.msgpack', 'onnx/*', 'openvino/*']) for m in ('BAAI/bge-small-en-v1.5', 'cross-encoder/ms-marco-MiniLM-L-6-v2')]"
USER root
COPY backend backend
COPY ml ml
COPY scripts scripts
COPY experiments/results experiments/results
COPY datasets/samples datasets/samples
USER recallx
WORKDIR /srv/recallx/backend
EXPOSE 8000
# Only the web container can reach this port, so its X-Forwarded-For header can be trusted.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

FROM backend AS all-in-one
COPY --from=interface /app/dist /srv/recallx/frontend/dist
ENV ENVIRONMENT=production DATABASE_URL=sqlite:////data/recallx.db PORT=8000
# Starts as root only to take over the mounted disk, then drops to the recallx user for good.
USER root
ENTRYPOINT ["sh", "/srv/recallx/scripts/container_start.sh"]
CMD []
