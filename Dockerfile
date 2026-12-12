FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    COMPLYDRIVE_ENV=production \
    COMPLYDRIVE_AUTH_DISABLED=0 \
    COMPLYDRIVE_SEED_DEMO=0 \
    COMPLYDRIVE_GRADIO=0 \
    COMPLYDRIVE_MLFLOW=0 \
    COMPLYDRIVE_COOKIE_SECURE=0

COPY pyproject.toml README.md ./
COPY src ./src
COPY scripts ./scripts
COPY data/raw ./data/raw
COPY data/reference ./data/reference
COPY data/knowledge ./data/knowledge

# Models are generated here. Local sqlite and MLflow stores are not copied in.
RUN pip install --no-cache-dir -e . \
    && python scripts/run_model_lab.py \
    && python scripts/train_risk_model.py

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os,urllib.request; p=os.environ.get('PORT','8080'); urllib.request.urlopen(f'http://127.0.0.1:{p}/health', timeout=3)"

CMD ["sh", "-c", "uvicorn complydrive.api.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips '*'"]
