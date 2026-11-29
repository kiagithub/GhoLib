#!/usr/bin/env bash
set -euo pipefail

# Build a double-clickable macOS GhoLib.app bundle in ./dist/GhoLib.app
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
APP_DIR="${REPO_ROOT}/dist/GhoLib.app"
CONTENTS="${APP_DIR}/Contents"

rm -rf "${APP_DIR}"
mkdir -p "${CONTENTS}/MacOS" "${CONTENTS}/Resources"

cat > "${CONTENTS}/Info.plist" << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>GhoLib</string>
  <key>CFBundleDisplayName</key>
  <string>GhoLib</string>
  <key>CFBundleIdentifier</key>
  <string>com.gholib.launcher</string>
  <key>CFBundleVersion</key>
  <string>1.0.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.0</string>
  <key>CFBundleExecutable</key>
  <string>GhoLib</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
</dict>
</plist>
EOF

cat > "${CONTENTS}/MacOS/GhoLib" << EOF
#!/usr/bin/env bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
osascript -e 'display notification "Starting Kindle Bridge & Docker..." with title "GhoLib"' >/dev/null 2>&1 || true
"${REPO_ROOT}/macos/gholib" start > /tmp/gholib-launcher.log 2>&1 || {
  osascript -e 'display alert "GhoLib failed to start" message "Check /tmp/gholib-launcher.log for details."' >/dev/null 2>&1 || true
  exit 1
}
EOF

chmod +x "${REPO_ROOT}/macos/gholib" "${CONTENTS}/MacOS/GhoLib"
echo "Built macOS app bundle at: ${APP_DIR}"
echo "Double-click GhoLib.app (or copy to /Applications) to launch GhoLib + Kindle Bridge automatically."
