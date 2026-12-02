FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OCR_ENGINE=tesseract \
    OCR_LANGUAGE=eng

WORKDIR /app

# Install Tesseract OCR (English + OSD script detection) and TLS certificates
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-osd \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install pinned Python dependencies before copying application code
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy backend source & Alembic migrations
COPY alembic.ini /app/alembic.ini
COPY alembic /app/alembic
COPY app /app/app

# Run as unprivileged user with shared writable storage mount points
RUN groupadd --system idpuser \
    && useradd --system --gid idpuser --home-dir /app --shell /sbin/nologin idpuser \
    && mkdir -p /app/storage/uploads /app/storage/temp \
    && chown -R idpuser:idpuser /app

USER idpuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4); raise SystemExit(0 if r.status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
