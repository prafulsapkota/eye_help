# Eye Protector

Eye Protector is a background utility designed for Ubuntu/Debian Linux desktop environments (using GNOME, Wayland, or X11) to help prevent eye strain by enforcing regular eye breaks using the 20-20-20 rule.

---

## Features

- **Background Daemon:** Runs silently in the background, tracking your screen time (default: 15 minutes).
- **Fullscreen Blocking Overlay:** Displays a fullscreen window (rendered in GTK4) that prevents keyboard and window-manager bypasses during the break (default: 30 seconds), displaying tips like looking at distant objects.
- **System Tray Integration:** A system tray icon (built with `pystray` and `pillow`) allowing you to pause/resume the timer, skip the next break, or quit the application.
- **Desktop Notifications:** Warns you 60 seconds before a break starts and confirms timer updates.
- **State Persistence:** Automatically saves your countdown state, so if the system restarts or crashes, your screen-time tracking resumes gracefully.
- **One-time Postpone:** Allows postponing the break (default: 5 minutes) once per session.
- **Customizable:** Settings are easily configured using a JSON configuration file.

---

## Prerequisites

To run the daemon and its GTK4 overlay window, the following system dependencies are required:

1. **Python 3.12+**
2. **Ubuntu GTK4 & PyGObject Libraries:** Needed for the fullscreen overlay script.
3. **uv:** A fast Python package installer and resolver.

---

## Installation (as an Ubuntu Program)

Follow these steps to install Eye Protector and integrate it with your GNOME desktop applications menu and startup services.

### 1. Install System Dependencies
Install GTK4, PyGObject, and Python 3.12 (if not already installed) on Ubuntu:
```bash
sudo apt update
sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-4.0 python3.12
```

### 2. Install `uv` (Fast Python Installer)
If you do not have `uv` installed, install it using the official script:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```
*Note: Restart your terminal after installing `uv` so it is added to your PATH.*

### 3. Run the Installer Script
Navigate to the project directory and run the installation script:
```bash
bash scripts/install.sh
```

**What the installer does:**
- Verifies Python 3.12 and `uv` are available.
- Creates a local Python virtual environment (`.venv`) to isolate dependencies.
- Installs Python dependencies (`pystray` and `pillow`).
- Registers **Eye Protector** in your GNOME Applications Menu (`~/.local/share/applications`), making it searchable and launchable via the desktop GUI.
- Sets up an Autostart entry (`~/.config/autostart`) so the app runs automatically every time you log in.

---

## Usage

### Launching the Application
- **Via GNOME Menu:** Press the `Super` key, search for **Eye Protector**, and click the icon to launch.
- **Manually via Terminal:**
  ```bash
  .venv/bin/python src/daemon.py &
  ```

### System Tray Controls
When running, a blue/grey eye icon will appear in your system tray (top bar or system status area). Right-click it to access:
- **Pause / Resume:** Temporarily pause screen-time tracking (icon changes to a paused state with a red line).
- **Skip next break:** Reset the current timer back to the start of the work interval.
- **Quit:** Cleanly stop and exit the background daemon.

### Fullscreen Overlay Controls
When the work timer expires:
- A fullscreen window will block your screen.
- You are shown a countdown timer and suggestions to look away.
- Standard close combinations (like `Escape` or `Alt+F4`) are intercepted and blocked.
- If it is your first prompt for the current session, you can click **Postpone 5 min (one-time)** to delay the break.

---

## Configuration

You can customize the intervals and appearance by editing the settings file located at `config/settings.json`:

```json
{
  "work_minutes": 15,
  "break_seconds": 30,
  "postpone_minutes": 5,
  "warning_seconds_before": 60,
  "overlay_bg_color": "#0a0a1a",
  "overlay_text_color": "#e0e8ff",
  "overlay_accent_color": "#4a90e2"
}
```

### Configuration Options:
- `work_minutes`: Duration of screen time before triggering a break (integer).
- `break_seconds`: Duration of the eye break (integer).
- `postpone_minutes`: Duration of a postponed session (integer).
- `warning_seconds_before`: Time before a break to send a desktop warning notification (integer).
- `overlay_bg_color`: Background hex color of the overlay window (string).
- `overlay_text_color`: Main text hex color of the overlay window (string).
- `overlay_accent_color`: Accent/timer hex color of the overlay window (string).

---

## Uninstallation

To stop the daemon, remove autostart/desktop entries, and clean up saved states:

```bash
bash scripts/uninstall.sh
```

You can optionally choose to delete or keep the saved state file when prompted. To completely delete all project files and the virtual environment, run:
```bash
rm -rf /path/to/eye_protector
```
