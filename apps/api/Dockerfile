# The API and the worker share this image; the command chooses which one runs.
#   docker build -t fieldwise-api apps/api
#   docker run fieldwise-api                                   # API on port 8000
#   docker run fieldwise-api python -m fieldwise.jobs          # worker

FROM python:3.13-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.18 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --no-default-groups --group ocr
COPY src ./src
RUN uv sync --locked --no-default-groups --group ocr

FROM python:3.13-slim-trixie
# Links the image to the repository on GitHub Container Registry, so it shares its access.
LABEL org.opencontainers.image.source="https://github.com/richajoshi66/fieldwise"
# OpenCV (used by RapidOCR) needs these shared libraries. Security fixes released
# since the base image was built are applied too.
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
# The app runs from its own virtual environment and never installs at runtime, so the
# base image's pip (and the old libraries it vendors) is removed.
RUN python -m pip uninstall -y pip && rm -rf /usr/local/lib/python3.13/ensurepip
RUN useradd --create-home --uid 10001 fieldwise
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY src ./src
COPY config ./config
COPY migrations ./migrations
COPY alembic.ini ./
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    FIELDWISE_ENV=production \
    FIELDWISE_STORAGE_DIR=/data/pages
RUN mkdir -p /data/pages && chown -R fieldwise /data
USER fieldwise
EXPOSE 8000
# Migrations run on start; they are idempotent and take a lock.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn fieldwise.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
