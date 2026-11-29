#!/usr/bin/env bash
# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Install (or uninstall) a macOS LaunchAgent so the Kindle USB/MTP host bridge
# runs automatically in the background at login without keeping a Terminal open.
#
# Usage:
#   ./tools/kindle_bridge/install_launch_agent.sh           # install & start
#   ./tools/kindle_bridge/install_launch_agent.sh uninstall # stop & remove

set -euo pipefail

LABEL="com.homelibrary.kindle-bridge"
PLIST_PATH="${HOME}/Library/LaunchAgents/${LABEL}.plist"
LOG_DIR="${HOME}/Library/Logs/HomeLibrary"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
RUNNER="${REPO_ROOT}/tools/kindle_bridge/run_kindle_bridge.sh"

if [[ "${1:-}" == "uninstall" ]]; then
  launchctl bootout "gui/$(id -u)/${LABEL}" 2>/dev/null || launchctl unload "${PLIST_PATH}" 2>/dev/null || true
  rm -f "${PLIST_PATH}"
  echo "[kindle-bridge] Uninstalled LaunchAgent (${LABEL})."
  exit 0
fi

mkdir -p "${HOME}/Library/LaunchAgents" "${LOG_DIR}"
chmod +x "${RUNNER}"

cat > "${PLIST_PATH}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${RUNNER}</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${REPO_ROOT}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>${LOG_DIR}/kindle-bridge.out.log</string>
  <key>StandardErrorPath</key>
  <string>${LOG_DIR}/kindle-bridge.err.log</string>
</dict>
</plist>
EOF

launchctl bootout "gui/$(id -u)/${LABEL}" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "${PLIST_PATH}"
echo "[kindle-bridge] Installed & started LaunchAgent (${LABEL})."
echo "[kindle-bridge] Logs: ${LOG_DIR}/kindle-bridge.out.log"
