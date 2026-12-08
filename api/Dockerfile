FROM python:3.11-slim

WORKDIR /app


ARG BUILD_COMMIT_SHA=unknown
ENV BUILD_COMMIT_SHA=${BUILD_COMMIT_SHA}
LABEL org.opencontainers.image.revision=${BUILD_COMMIT_SHA}





RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
COPY src/ src/
RUN pip install --no-cache-dir -e .

CMD ["uvicorn", "src.app:app", "--no-proxy-headers", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
