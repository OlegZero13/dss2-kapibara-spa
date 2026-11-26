FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/srv/venv \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /srv/app
COPY app/pyproject.toml app/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app/kapibara ./kapibara
COPY web /srv/web

RUN useradd --uid 10001 --create-home kapi && mkdir -p /data && chown kapi /data
USER kapi

ENV PATH=/srv/venv/bin:$PATH \
    WEB_DIR=/srv/web \
    DB_PATH=/data/kapibara.db \
    HOST=0.0.0.0

EXPOSE 8000 8001
CMD ["python", "-m", "kapibara"]
