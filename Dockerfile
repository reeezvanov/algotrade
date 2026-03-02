FROM python:3.13.5-bookworm

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    LC_CTYPE=en_US.UTF-8 \
    LANG=en_US.UTF-8

COPY ./pyproject.toml /app/pyproject.toml
RUN pip install --no-cache-dir --upgrade .

COPY ./alembic.ini /app/alembic.ini
COPY ./settings.py /app/settings.py
COPY ./migrations /app/migrations/
COPY ./tests /app/tests/
COPY ./src /app/src/
