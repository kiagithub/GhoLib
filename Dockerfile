# syntax=docker/dockerfile:1

ARG CALIBRE_RELEASE=9.20.0

# ==========================================================================
# STAGE 1: Frontend Builder - Build React + Vite + Tailwind SPA
# ==========================================================================
FROM node:22-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
COPY frontend/ ./
RUN npm run build

# ==========================================================================
# STAGE 2: Python & Calibre CLI Dependencies
# ==========================================================================
FROM ghcr.io/linuxserver/baseimage-ubuntu:noble AS dependencies

ARG CALIBRE_RELEASE
SHELL ["/bin/bash", "-c"]

RUN \
  apt-get update && \
  apt-get install -y --no-install-recommends software-properties-common && \
  add-apt-repository ppa:deadsnakes/ppa && \
  apt-get update && \
  apt-get install -y --no-install-recommends \
    build-essential \
    python3.13-dev \
    python3.13-venv \
    python3.13 \
    libmagic1 \
    libxslt1.1 \
    xz-utils \
    curl && \
  ln -sf /usr/bin/python3.13 /usr/bin/python3 && \
  python3.13 -m venv /lsiopy && \
  /lsiopy/bin/python -m ensurepip --upgrade && \
  /lsiopy/bin/pip install -U --no-cache-dir pip wheel

COPY --chown=abc:abc requirements.txt /app/gholib/
RUN \
  /lsiopy/bin/pip install -U --no-cache-dir \
    --find-links https://wheel-index.linuxserver.io/ubuntu/ \
    -r /app/gholib/requirements.txt \
    uv

RUN \
  mkdir -p /app/calibre && \
  if [ "$(uname -m)" == "x86_64" ]; then \
    curl -fsSL -o /calibre.txz "https://download.calibre-ebook.com/${CALIBRE_RELEASE}/calibre-${CALIBRE_RELEASE}-x86_64.txz"; \
  elif [ "$(uname -m)" == "aarch64" ]; then \
    curl -fsSL -o /calibre.txz "https://download.calibre-ebook.com/${CALIBRE_RELEASE}/calibre-${CALIBRE_RELEASE}-arm64.txz"; \
  fi && \
  tar xf /calibre.txz -C /app/calibre && \
  rm /calibre.txz && \
  # Strip GUI-only Calibre localization & QtWebEngine/doc bloat (~120 MB saved for headless CLI)
  rm -rf /app/calibre/resources/localization/locales /app/calibre/resources/content-server/locales /app/calibre/lib/libQt6WebEngine* 2>/dev/null || true

# ==========================================================================
# STAGE 3: Lean GhoLib Final Runtime Image (Zero Node, Zero Legacy Daemons)
# ==========================================================================
FROM ghcr.io/linuxserver/baseimage-ubuntu:noble

ARG BUILD_DATE
ARG VERSION=1.0.0
ARG CALIBRE_RELEASE

LABEL build_version="GhoLib ${VERSION}"
LABEL build_date="${BUILD_DATE}"

SHELL ["/bin/bash", "-c"]

COPY --from=dependencies /lsiopy /lsiopy
COPY --from=dependencies /app/calibre /app/calibre
COPY --from=dependencies /usr/bin/python3.13 /usr/bin/python3.13
COPY --from=dependencies /usr/lib/python3.13 /usr/lib/python3.13

RUN \
  apt-get update && \
  apt-get install -y --no-install-recommends software-properties-common && \
  add-apt-repository ppa:deadsnakes/ppa && \
  apt-get update && \
  apt-get install -y --no-install-recommends \
    python3.13 \
    sqlite3 \
    inotify-tools \
    libmagic1 \
    libxslt1.1 \
    libfontconfig1 \
    libfreetype6 \
    libxi6 \
    libdbus-1-3 \
    libxcb-cursor0 \
    libglib2.0-0t64 \
    xdg-utils \
    libxtst6 \
    libxrandr2 \
    libxkbfile1 \
    libxcomposite1 \
    libxcursor1 \
    libxfixes3 \
    libxrender1 \
    libopengl0 \
    libnss3 \
    libxkbcommon0 \
    libegl1 \
    libxdamage1 \
    libgl1 \
    libglx-mesa0 \
    curl && \
  /app/calibre/calibredb --version && \
  ln -sf /usr/bin/python3.13 /usr/bin/python3 && \
  ln -sf /lsiopy/bin/uv /usr/local/bin/uv && \
  apt-get -y purge software-properties-common && \
  apt-get -y autoremove && \
  rm -rf /tmp/* /var/lib/apt/lists/* /var/tmp/* /root/.cache

COPY --chown=abc:abc . /app/gholib/
COPY --from=frontend-builder --chown=abc:abc /frontend/dist /app/gholib/cps/static/spa

RUN \
  cp -R /app/gholib/root/* / && \
  rm -rf /app/gholib/root/ /app/gholib/frontend/ && \
  chmod +x /app/gholib/scripts/setup-gholib.sh && \
  /app/gholib/scripts/setup-gholib.sh && \
  echo "$VERSION" >| /app/GHOLIB_RELEASE && \
  echo "$CALIBRE_RELEASE" > /CALIBRE_RELEASE

ENV CALIBRE_CONFIG_DIR=/config/.config/calibre \
    UV_PYTHON_INSTALL_DIR=/config/.local/share/uv/python \
    UV_CACHE_DIR=/config/.cache/uv

WORKDIR /config
EXPOSE 8083
VOLUME /config
VOLUME /gholib-ingest
VOLUME /calibre-library

HEALTHCHECK --interval=30s --timeout=3s --start-period=60s --retries=3 \
  CMD curl -fsL --connect-timeout 1 --max-time 2 http://localhost:${GHOLIB_PORT:-8083}/ || curl -fsL -k --connect-timeout 1 --max-time 2 https://localhost:${GHOLIB_PORT:-8083}/ || exit 1
