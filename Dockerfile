FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    GARDEFOU_POLICY_DIR=/app/config/policies GARDEFOU_MODEL_DIR=/app/models/baseline \
    GARDEFOU_AUDIT_FILE=/var/log/gardefou/gardefou-audit.jsonl
COPY pyproject.toml README.md ./
COPY gardefou ./gardefou
COPY dataset_fr ./dataset_fr
COPY training ./training
COPY bench ./bench
RUN pip install --no-cache-dir ".[encoder]" && useradd -r -u 10001 gardefou && mkdir -p /var/log/gardefou && chown gardefou /var/log/gardefou
COPY config ./config
COPY models ./models
USER gardefou
EXPOSE 8080
HEALTHCHECK CMD python -c "import httpx; httpx.get('http://127.0.0.1:8080/healthz').raise_for_status()"
CMD ["gardefou"]
