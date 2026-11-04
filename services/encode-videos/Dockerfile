# syntax=docker/dockerfile:1

# Build-Steuerung: Basisimages als Tag plus Digest (Digest per `docker buildx imagetools inspect <tag>`)
ARG PYTHON_IMAGE=python:3.14-slim-trixie@sha256:82abc9f53600280b0757126f83c5a7d47088592d2acb6b4c0b9e97f76865508c
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.6@sha256:af22a52f5eafef3d78e551599d405c02df61919d18028f0cea8eda93bc9986d0

# Nur das uv-Binär; es gelangt nie ins Runtime-Image
FROM ${UV_IMAGE} AS uv

# Abhängigkeiten des Kodierdienstes aus dem Lockfile; eigene Schicht, ändert sich nur mit uv.lock
FROM ${PYTHON_IMAGE} AS dependencies
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
WORKDIR /app
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=/app/pyproject.toml \
    --mount=type=bind,source=uv.lock,target=/app/uv.lock \
    --mount=type=bind,source=packages/core/pyproject.toml,target=/app/packages/core/pyproject.toml \
    --mount=type=bind,source=services/encode-videos/pyproject.toml,target=/app/services/encode-videos/pyproject.toml \
    set -eux; \
    uv sync --frozen --no-dev --no-install-workspace --package upb-sync-encode-videos;

# Kern und Kodierdienst als Wheels in /opt/venv; die Quellen bleiben in dieser Stage
FROM dependencies AS builder
COPY pyproject.toml uv.lock /app/
COPY packages/core/pyproject.toml /app/packages/core/
COPY packages/core/src/ /app/packages/core/src/
COPY services/encode-videos/pyproject.toml /app/services/encode-videos/
COPY services/encode-videos/src/ /app/services/encode-videos/src/
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    set -eux; \
    uv sync --frozen --no-dev --no-editable --package upb-sync-encode-videos;

# Build-Kennung des Kodierdienstes (D65): Commit aus .git/HEAD, refs/ und packed-refs ohne git; nur die
# Ergebnisdatei gelangt ins Image
FROM ${PYTHON_IMAGE} AS build-info
RUN --mount=type=bind,source=.,target=/context \
    --mount=type=bind,source=scripts/build/read_build_commit.py,target=/usr/local/bin/read_build_commit.py \
    set -eux; \
    read_build_commit.py /context /build-info/commit;

# Kodierdienst encode-videos (dauerhaft, ohne Netz) ohne Healthcheck; Nutzer upb-sync (UID/GID 1000)
FROM ${PYTHON_IMAGE} AS runtime
ARG FFMPEG_VERSION=7:7.1.5-0+deb13u1
RUN --mount=type=bind,source=services/encode-videos/scripts/install_ffmpeg.sh,target=/usr/local/bin/install_ffmpeg.sh \
    set -eux; \
    install_ffmpeg.sh "${FFMPEG_VERSION}";
RUN set -eux; \
    groupadd --gid 1000 upb-sync; \
    useradd --uid 1000 --gid 1000 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin upb-sync;
COPY --from=builder /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SYNC_ROOT=/srv/upb-sync
WORKDIR /srv/upb-sync
COPY --from=build-info /build-info/commit /usr/local/share/upb-sync/build-commit
USER upb-sync
ENTRYPOINT ["/opt/venv/bin/encode-videos"]
CMD []
