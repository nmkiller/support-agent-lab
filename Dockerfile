FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV MODEL_BACKEND=fake
ENV DEMO_MODE=true
ENV DATABASE_URL=sqlite+pysqlite:////tmp/support_agent.db

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src

RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir .

EXPOSE 8000
CMD ["sh", "-c", "uvicorn support_agent.api:app --host 0.0.0.0 --port ${PORT:-8000}"]