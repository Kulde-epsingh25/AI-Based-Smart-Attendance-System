FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/app \
    MPLCONFIGDIR=/tmp/matplotlib

WORKDIR /app

# System libraries needed for building insightface extensions and headless OpenCV/ONNX runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libglib2.0-0 \
    libgomp1 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-cloud.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements-cloud.txt

# Copy backend modules and passive PAD ONNX binary
COPY app ./app
COPY services ./services
COPY repositories ./repositories
COPY src ./src
COPY vision ./vision
COPY migrations ./migrations
COPY scripts ./scripts
COPY models ./models
COPY run_api.py ./run_api.py

# Pre-download InsightFace buffalo_l models into /app/.insightface so cold starts do not time out
RUN python -c "from insightface.app import FaceAnalysis; FaceAnalysis(name='buffalo_l', allowed_modules=['detection', 'recognition'])"

# Ensure writable runtime folders for SQLite DB, face embeddings, logs, and non-root cloud runners (UID 1000)
RUN mkdir -p /app/data/raw /app/data/processed /app/data/embeddings /app/data/leave_attachments /app/logs /app/backups && \
    chmod -R 777 /app/data /app/logs /app/backups /app/app /app/.insightface

# Supports Render ($PORT) and Hugging Face Spaces Docker (7860 default when PORT is unset by platform)
EXPOSE 8000 7860

CMD ["sh", "-c", "uvicorn app.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
