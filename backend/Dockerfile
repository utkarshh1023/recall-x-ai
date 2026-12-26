# Build context is the repository root, because the API reads ml/artifacts and experiments/results.
FROM python:3.12-slim-bookworm
# cpu: small image. gpu: keep the CUDA libraries that the default PyTorch wheel brings.
ARG TORCH=cpu
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 HF_HOME=/models/huggingface SPEECH_MODEL_DIR=/models/speech DATA_DIR=/data
WORKDIR /srv/recallx
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/requirements.txt
RUN if [ "$TORCH" = "cpu" ]; then \
      pip install "$(grep -oE '^torch==[0-9.]+' backend/requirements.txt)" --index-url https://download.pytorch.org/whl/cpu && \
      grep -vE '^(torch|nvidia-|cuda-|triton)' backend/requirements.txt > /tmp/requirements.txt; \
    else cp backend/requirements.txt /tmp/requirements.txt; fi && pip install -r /tmp/requirements.txt
COPY backend backend
COPY ml ml
COPY scripts scripts
COPY experiments/results experiments/results
COPY datasets/samples datasets/samples
RUN useradd --create-home --uid 10001 recallx && mkdir -p /data /models && chown -R recallx /data /models
USER recallx
WORKDIR /srv/recallx/backend
EXPOSE 8000
# Only the web container can reach this port, so its X-Forwarded-For header can be trusted.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
