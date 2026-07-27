#!/usr/bin/env bash
# Eye Protector — Uninstall Script
#
# Stops any running daemon process, removes the autostart entry,
# and optionally removes saved state data.
#
# Usage:  bash scripts/uninstall.sh

set -euo pipefail

AUTOSTART_FILE="$HOME/.config/autostart/eye-protector.desktop"
APP_MENU_FILE="$HOME/.local/share/applications/eye-protector.desktop"
STATE_DIR="$HOME/.local/share/eye_protector"

echo "=== Eye Protector Uninstaller ==="
echo ""

# ---------------------------------------------------------------------------
# 1. Stop running daemon
# ---------------------------------------------------------------------------
if pgrep -f "daemon.py" &>/dev/null; then
    echo "[1/3] Stopping running daemon..."
    pkill -f "daemon.py" && echo "      Stopped."
else
    echo "[1/3] Daemon is not running."
fi

# ---------------------------------------------------------------------------
# 2. Remove autostart & desktop application entries
# ---------------------------------------------------------------------------
removed_any=false
if [ -f "$AUTOSTART_FILE" ]; then
    rm -f "$AUTOSTART_FILE"
    echo "[2/3] Removed autostart entry: $AUTOSTART_FILE"
    removed_any=true
fi
if [ -f "$APP_MENU_FILE" ]; then
    rm -f "$APP_MENU_FILE"
    echo "      Removed desktop application entry: $APP_MENU_FILE"
    update-desktop-database "$HOME/.local/share/applications" &>/dev/null || true
    removed_any=true
fi

if [ "$removed_any" = false ]; then
    echo "[2/3] No autostart or desktop entries found."
fi

# ---------------------------------------------------------------------------
# 3. Optionally remove saved state
# ---------------------------------------------------------------------------
if [ -d "$STATE_DIR" ]; then
    read -r -p "[3/3] Remove saved state data at $STATE_DIR? [y/N] " answer
    if [[ "$answer" =~ ^[Yy]$ ]]; then
        rm -rf "$STATE_DIR"
        echo "      Removed."
    else
        echo "      Kept."
    fi
else
    echo "[3/3] No state data found."
fi

echo ""
echo "=== Uninstall complete. ==="
echo "The .venv and project files were NOT removed."
echo "To fully delete, run:  rm -rf $(dirname "$(dirname "${BASH_SOURCE[0]}")")"
