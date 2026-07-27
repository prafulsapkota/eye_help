#!/usr/bin/env bash
# Eye Protector — Install Script
#
# Sets up the Python 3.12 virtual environment, installs dependencies,
# and registers the app to auto-start on GNOME login via a .desktop file.
#
# Usage:  bash scripts/install.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$PROJECT_DIR/.venv"
AUTOSTART_DIR="$HOME/.config/autostart"
DESKTOP_FILE="$AUTOSTART_DIR/eye-protector.desktop"

echo "=== Eye Protector Installer ==="
echo "Project: $PROJECT_DIR"
echo ""

# ---------------------------------------------------------------------------
# 1. Check Python 3.12 & System Dependencies
# ---------------------------------------------------------------------------
if ! command -v python3.12 &>/dev/null; then
    echo "ERROR: python3.12 not found. Please install it first."
    exit 1
fi
echo "[1/5] Python 3.12 found: $(python3.12 --version)"

# Check for GTK4 & PyGObject dependencies (used for overlay.py)
echo "      Checking system GTK4 / PyGObject dependencies..."
if ! python3 -c "import gi; gi.require_version('Gtk', '4.0')" &>/dev/null; then
    echo "      WARNING: System GTK4 / PyGObject bindings not found."
    echo "      Please install them on Ubuntu using:"
    echo "      sudo apt update && sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-4.0"
else
    echo "      System GTK4 and PyGObject bindings found."
fi

# ---------------------------------------------------------------------------
# 2. Check uv
# ---------------------------------------------------------------------------
if ! command -v uv &>/dev/null; then
    echo "ERROR: 'uv' not found. Install via: curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
fi
echo "[2/5] uv found: $(uv --version)"

# ---------------------------------------------------------------------------
# 3. Create / refresh virtual environment
# ---------------------------------------------------------------------------
echo "[3/5] Setting up Python 3.12 virtual environment..."
if [ ! -d "$VENV_DIR" ]; then
    uv venv --python 3.12 "$VENV_DIR"
    echo "      Created new venv at $VENV_DIR"
else
    echo "      Venv already exists at $VENV_DIR"
fi

# ---------------------------------------------------------------------------
# 4. Install Python dependencies
# ---------------------------------------------------------------------------
echo "[4/5] Installing dependencies (pystray, pillow)..."
uv pip install --project "$PROJECT_DIR" pystray pillow

# ---------------------------------------------------------------------------
# 5. Create autostart & applications menu .desktop entries
# ---------------------------------------------------------------------------
echo "[5/5] Registering autostart & desktop application entries..."
mkdir -p "$AUTOSTART_DIR"
mkdir -p "$HOME/.local/share/applications"

# Shared desktop entry contents
DESKTOP_CONTENT="[Desktop Entry]
Version=1.0
Type=Application
Name=Eye Protector
Comment=Reminds you to take eye breaks to protect your eyes
Exec=$VENV_DIR/bin/python $PROJECT_DIR/src/daemon.py --config $PROJECT_DIR/config/settings.json
Icon=dialog-information
Terminal=false
Categories=Utility;Settings;
StartupNotify=false"

# 1. Write Autostart Desktop Entry
echo "$DESKTOP_CONTENT
Hidden=false
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=5" > "$DESKTOP_FILE"
echo "      Written autostart entry: $DESKTOP_FILE"

# 2. Write Applications Menu Desktop Entry
APP_MENU_FILE="$HOME/.local/share/applications/eye-protector.desktop"
echo "$DESKTOP_CONTENT" > "$APP_MENU_FILE"
echo "      Written applications menu entry: $APP_MENU_FILE"
update-desktop-database "$HOME/.local/share/applications" &>/dev/null || true

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo ""
echo "=== Installation complete! ==="
echo ""
echo "  To start NOW (without rebooting):"
echo "    $VENV_DIR/bin/python $PROJECT_DIR/src/daemon.py &"
echo ""
echo "  To stop:"
echo "    pkill -f 'daemon.py'"
echo ""
echo "  Settings file:"
echo "    $PROJECT_DIR/config/settings.json"
echo ""
echo "  The app will start automatically on your next login."
