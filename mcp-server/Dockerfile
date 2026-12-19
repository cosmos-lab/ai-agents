FROM python:3.12-slim

RUN groupadd -g 10001 mcpuser && \
    useradd -u 10001 -g mcpuser -s /sbin/nologin -m mcpuser

WORKDIR /app

COPY pyproject.toml .
COPY src/ ./src/

RUN pip install --no-cache-dir . && \
    chown -R 10001:10001 /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER 10001:10001

EXPOSE 8080

CMD ["python", "-m", "src.server"]
