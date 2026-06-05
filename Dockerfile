FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml README.md README_DATABASE.md Makefile ./
COPY app ./app
COPY alembic ./alembic
COPY scripts ./scripts
COPY tests ./tests
COPY alembic.ini ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir .

CMD ["python", "-c", "print('Database tooling container ready')"]
