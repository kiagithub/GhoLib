#!/usr/bin/env bash
# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Start the native macOS Kindle USB/MTP host bridge so Dockerized Home Library
# can detect and manage 2024+ MTP Kindles (Paperwhite 12th gen, Colorsoft, Scribe)
# as well as older USB Kindles.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# Load optional settings from .env without overriding already-exported env vars.
if [[ -f "${REPO_ROOT}/.env" ]]; then
  while IFS='=' read -r key value; do
    [[ -z "${key}" || "${key}" == \#* ]] && continue
    key="${key// /}"
    case "${key}" in
      KINDLE_BRIDGE_HOST|KINDLE_BRIDGE_PORT|KINDLE_BRIDGE_TOKEN|CALIBRE_DEBUG_PATH|KINDLE_BRIDGE_MOCK_DIR)
        if [[ -z "${!key:-}" ]]; then
          value="${value%\"}"
          value="${value#\"}"
          value="${value%\'}"
          value="${value#\'}"
          export "${key}=${value}"
        fi
        ;;
    esac
  done < "${REPO_ROOT}/.env"
fi

# Note: Bind to 0.0.0.0 only if Docker Desktop needs host.docker.internal on a
# non-loopback interface; default 127.0.0.1 works with Docker Desktop on macOS.
exec python3 "${REPO_ROOT}/tools/kindle_bridge/bridge.py" "$@"
