FROM python:3.11-slim AS ml_base

# System deps for PyTorch + LightGBM
RUN apt-get update && apt-get install -y \
    gcc g++ \
    libgomp1 \
    git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install heavy ML deps first (long cache)
RUN pip install --no-cache-dir \
    torch --index-url https://download.pytorch.org/whl/cpu \
    lightgbm \
    stable-baselines3 \
    gymnasium \
    transformers \
    onnx \
    onnxruntime

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source
COPY python/ python/
COPY infra/configs/ infra/configs/
COPY scripts/ scripts/
COPY notebooks/ notebooks/

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

LABEL org.opencontainers.image.title="HFT ML Training"
LABEL org.opencontainers.image.version="2.0.0"

CMD ["python", "-m", "scripts.train_models"]
