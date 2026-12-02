FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

# Create non-root runtime user
RUN groupadd --system appuser && useradd --system --gid appuser appuser

COPY pyproject.toml README.md ./
COPY unwind_coach ./unwind_coach
COPY data ./data

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir . \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

# Serves the ADK web / API server on Cloud Run ($PORT)
CMD ["sh", "-c", "adk web . --host 0.0.0.0 --port ${PORT}"]
