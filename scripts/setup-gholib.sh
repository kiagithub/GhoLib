#!/bin/bash
set -euo pipefail

# Make required directories for GhoLib runtime
make_dirs () {
    install -d -o abc -g abc /app/gholib/metadata_change_logs
    install -d -o abc -g abc /app/gholib/metadata_temp
    install -d -o abc -g abc /gholib-ingest
    install -d -o abc -g abc /calibre-library
}

# Change ownership & permissions on active s6-overlay service scripts
change_script_permissions () {
    chown -R abc:abc /etc/s6-overlay
    for script in /etc/s6-overlay/s6-rc.d/*/run; do
        if [ -f "$script" ]; then
            chmod +x "$script"
        fi
    done
}

echo "Running GhoLib docker image setup..."
make_dirs
change_script_permissions
echo "GhoLib image setup complete."
