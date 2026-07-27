#!/usr/bin/env python3
"""
Eye Protector Daemon.

Runs in the background and enforces eye-break discipline:
  - Tracks screen time (default: 15 minutes).
  - Triggers a fullscreen break overlay (default: 30 seconds).
  - Provides a system tray icon for pause / skip / quit controls.
  - Supports one postpone per break session.
  - Sends desktop notifications before each break.
  - Persists state so a crash or restart resumes gracefully.

Requires Python 3.12. The overlay is rendered by src/overlay.py using
the system python3 (which has GTK4 / gi bindings available).

Usage:
    .venv/bin/python src/daemon.py [--config path/to/settings.json]
"""

import argparse
import json
import logging
import os
import pathlib
import signal
import subprocess
import sys
import threading
import time

import pystray
from PIL import Image, ImageDraw, ImageFont


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("eye_protector")


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "settings.json"
OVERLAY_SCRIPT = PROJECT_ROOT / "src" / "overlay.py"
STATE_DIR = pathlib.Path.home() / ".local" / "share" / "eye_protector"
STATE_FILE = STATE_DIR / "state.json"


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class State:
    """
    Mutable daemon state, persisted to disk after every change.

    Attributes:
        paused: Whether the work timer is currently paused.
        postpone_used: Whether the one-time postpone has been consumed
                       for the current session since last reset.
        next_break_at: Monotonic timestamp (float) of the next break.
        work_seconds: Configured work interval in seconds.
    """

    def __init__(self, work_seconds):
        """
        Initialise a fresh state.

        Args:
            work_seconds: Total work interval in seconds before a break.
        """
        self.paused = False
        self.postpone_used = False
        self.work_seconds = work_seconds
        self.next_break_at = time.monotonic() + work_seconds

    def save(self):
        """Persist current state to STATE_FILE."""
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "paused": self.paused,
            "postpone_used": self.postpone_used,
            "remaining_seconds": max(0, int(self.next_break_at - time.monotonic())),
            "work_seconds": self.work_seconds,
        }
        try:
            STATE_FILE.write_text(json.dumps(payload, indent=2))
        except OSError as exc:
            log.warning("Could not save state: %s", exc)

    @classmethod
    def load(cls, work_seconds):
        """
        Load state from STATE_FILE, falling back to a fresh state.

        Args:
            work_seconds: Configured work interval in seconds.

        Returns:
            A State instance with restored or fresh values.
        """
        state = cls(work_seconds)
        if not STATE_FILE.exists():
            return state
        try:
            data = json.loads(STATE_FILE.read_text())
            remaining = int(data.get("remaining_seconds", work_seconds))
            # Clamp: if the saved remaining is unreasonably large, reset
            remaining = min(remaining, work_seconds)
            state.next_break_at = time.monotonic() + max(10, remaining)
            state.paused = bool(data.get("paused", False))
            state.postpone_used = bool(data.get("postpone_used", False))
            log.info("Resumed state: %ds until next break", remaining)
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            log.warning("Could not load state (%s) — starting fresh.", exc)
        return state


# ---------------------------------------------------------------------------
# Tray icon image generation
# ---------------------------------------------------------------------------

def _make_tray_icon(paused=False):
    """
    Generate a PIL Image for the system tray icon.

    Args:
        paused: If True, renders the icon in a muted/paused style.

    Returns:
        A PIL Image (64×64) representing the eye protector tray icon.
    """
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Background circle
    bg = (80, 80, 100, 200) if paused else (20, 60, 160, 220)
    draw.ellipse([2, 2, size - 2, size - 2], fill=bg)

    # Eye white
    draw.ellipse([10, 18, 54, 46], fill=(240, 240, 255, 255))

    # Iris
    iris_color = (100, 100, 120, 255) if paused else (60, 120, 220, 255)
    draw.ellipse([20, 22, 44, 42], fill=iris_color)

    # Pupil
    draw.ellipse([27, 27, 37, 37], fill=(10, 10, 20, 255))

    # Paused: diagonal stripe overlay
    if paused:
        draw.line([12, 12, 52, 52], fill=(200, 80, 80, 180), width=4)

    return img


# ---------------------------------------------------------------------------
# Desktop notifications
# ---------------------------------------------------------------------------

def _notify(summary, body, urgency="normal"):
    """
    Send a desktop notification via notify-send.

    Args:
        summary: Short notification title.
        body: Longer notification body text.
        urgency: 'low', 'normal', or 'critical'.
    """
    try:
        subprocess.Popen(
            [
                "notify-send",
                "--app-name=Eye Protector",
                f"--urgency={urgency}",
                "--icon=dialog-information",
                summary,
                body,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        log.debug("notify-send not available")


# ---------------------------------------------------------------------------
# Overlay launcher
# ---------------------------------------------------------------------------

def _launch_overlay(settings, allow_postpone):
    """
    Launch the GTK4 overlay as a subprocess using system python3.

    Blocks until the overlay closes and returns the exit code:
        0 -- break completed
        1 -- postpone requested
        2 -- unexpected error

    Args:
        settings: Dict of loaded settings (colors, break_seconds, etc.).
        allow_postpone: Whether to show the postpone button.

    Returns:
        Integer exit code from the overlay process.
    """
    cmd = [
        "python3",
        str(OVERLAY_SCRIPT),
        "--break-seconds", str(settings["break_seconds"]),
        "--bg", settings["overlay_bg_color"],
        "--fg", settings["overlay_text_color"],
        "--accent", settings["overlay_accent_color"],
    ]
    if allow_postpone:
        cmd.append("--allow-postpone")

    env = os.environ.copy()
    # Ensure the overlay can connect to the Wayland / X display
    env.setdefault("DISPLAY", ":0")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")

    try:
        result = subprocess.run(cmd, env=env)
        return result.returncode
    except Exception as exc:
        log.error("Failed to launch overlay: %s", exc)
        return 2


# ---------------------------------------------------------------------------
# Main daemon class
# ---------------------------------------------------------------------------

class EyeProtectorDaemon:
    """
    Core daemon: manages the work/break cycle and tray icon.

    The daemon runs two concurrent concerns:
      1. A countdown loop (in its own thread) that fires the overlay.
      2. A pystray tray icon (blocking the main thread) for user control.
    """

    def __init__(self, settings):
        """
        Initialise the daemon.

        Args:
            settings: Dict loaded from settings.json.
        """
        self._settings = settings
        self._work_seconds = settings["work_minutes"] * 60
        self._state = State.load(self._work_seconds)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._overlay_active = False
        self._tray = None

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def run(self):
        """Start the daemon: launch the timer thread and the tray icon."""
        log.info("Eye Protector started. Next break in ~%ds.", self._time_until_break())

        # Register graceful shutdown signals
        signal.signal(signal.SIGTERM, self._handle_signal)
        signal.signal(signal.SIGINT, self._handle_signal)

        # Timer runs in a daemon thread (dies when main thread exits)
        timer_thread = threading.Thread(target=self._timer_loop, name="timer", daemon=True)
        timer_thread.start()

        # Tray icon blocks the main thread
        self._run_tray()

        # Reached here only after tray quits
        self._stop_event.set()
        self._state.save()
        log.info("Eye Protector stopped.")

    # ------------------------------------------------------------------
    # Timer loop
    # ------------------------------------------------------------------

    def _timer_loop(self):
        """
        Main countdown loop running in a background thread.

        Sleeps in short intervals to remain responsive to pause/stop
        signals, and fires the overlay when the work interval expires.
        """
        warning_sent = False

        while not self._stop_event.is_set():
            time.sleep(1)

            with self._lock:
                if self._state.paused or self._overlay_active:
                    # Extend the target time so paused time doesn't count
                    self._state.next_break_at += 1
                    self._state.save()
                    warning_sent = False
                    continue

            remaining = self._time_until_break()

            # Warning notification 60 seconds before break
            warning_at = self._settings.get("warning_seconds_before", 60)
            if not warning_sent and 0 < remaining <= warning_at:
                _notify(
                    "Break in 1 minute",
                    "Prepare to look away from the screen.",
                    urgency="normal",
                )
                warning_sent = True

            if remaining <= 0:
                warning_sent = False
                self._trigger_break()

    def _trigger_break(self):
        """
        Fire the eye-break overlay, handle postpone logic, then reset timer.
        """
        with self._lock:
            allow_postpone = not self._state.postpone_used
            self._overlay_active = True

        _notify(
            "Eye Break Time!",
            "Screen blocked. Please look away for 30 seconds.",
            urgency="critical",
        )

        # Update tray icon to show break is active
        if self._tray:
            self._tray.icon = _make_tray_icon(paused=True)

        log.info("Break started. allow_postpone=%s", allow_postpone)
        exit_code = _launch_overlay(self._settings, allow_postpone=allow_postpone)
        log.info("Overlay closed with exit_code=%d", exit_code)

        with self._lock:
            self._overlay_active = False

            if exit_code == 1:
                # Postpone requested
                self._state.postpone_used = True
                delay = self._settings.get("postpone_minutes", 5) * 60
                self._state.next_break_at = time.monotonic() + delay
                log.info("Break postponed by %d seconds.", delay)
                _notify(
                    "Break postponed",
                    f"Next break in {self._settings.get('postpone_minutes', 5)} minutes.",
                )
            else:
                # Break completed — full reset
                self._state.postpone_used = False
                self._state.next_break_at = time.monotonic() + self._work_seconds
                log.info("Break completed. Next break in %ds.", self._work_seconds)

            self._state.save()

        # Restore tray icon
        if self._tray:
            self._tray.icon = _make_tray_icon(paused=self._state.paused)

    # ------------------------------------------------------------------
    # Tray icon
    # ------------------------------------------------------------------

    def _run_tray(self):
        """Create and run the system tray icon (blocks until quit)."""
        menu = pystray.Menu(
            pystray.MenuItem("Eye Protector", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Pause / Resume",
                self._on_pause_toggle,
                checked=lambda item: self._state.paused,
            ),
            pystray.MenuItem("Skip next break", self._on_skip_next),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._on_quit),
        )

        self._tray = pystray.Icon(
            name="eye_protector",
            icon=_make_tray_icon(paused=self._state.paused),
            title="Eye Protector",
            menu=menu,
        )
        self._tray.run()

    def _on_pause_toggle(self, icon, item):
        """Toggle the paused state when the user clicks Pause/Resume."""
        with self._lock:
            self._state.paused = not self._state.paused
            self._state.save()

        icon.icon = _make_tray_icon(paused=self._state.paused)
        status = "paused" if self._state.paused else "resumed"
        log.info("Timer %s.", status)
        _notify(
            "Eye Protector",
            f"Timer {status}." + (" Breaks will not fire while paused." if self._state.paused else ""),
        )

    def _on_skip_next(self, icon, item):
        """Skip the next scheduled break and reset the full work timer."""
        with self._lock:
            self._state.next_break_at = time.monotonic() + self._work_seconds
            self._state.postpone_used = False
            self._state.save()
        log.info("Next break skipped. Timer reset.")
        _notify("Next break skipped", f"Break timer reset to {self._settings['work_minutes']} minutes.")

    def _on_quit(self, icon, item):
        """Quit the daemon cleanly."""
        log.info("Quit requested via tray.")
        icon.stop()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _time_until_break(self):
        """Return seconds remaining until the next break (float)."""
        return self._state.next_break_at - time.monotonic()

    def _handle_signal(self, signum, frame):
        """Handle SIGTERM / SIGINT for graceful shutdown."""
        log.info("Received signal %d — shutting down.", signum)
        self._stop_event.set()
        if self._tray:
            self._tray.stop()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def load_settings(config_path):
    """
    Load settings from the given JSON file.

    Args:
        config_path: Path-like to the settings.json file.

    Returns:
        Dict of settings with defaults applied for missing keys.

    Raises:
        FileNotFoundError: If config_path does not exist.
        json.JSONDecodeError: If the file is not valid JSON.
    """
    defaults = {
        "work_minutes": 15,
        "break_seconds": 30,
        "postpone_minutes": 5,
        "warning_seconds_before": 60,
        "overlay_bg_color": "#0a0a1a",
        "overlay_text_color": "#e0e8ff",
        "overlay_accent_color": "#4a90e2",
    }
    path = pathlib.Path(config_path)
    if not path.exists():
        log.warning("Config file not found at %s — using defaults.", path)
        return defaults
    with path.open() as f:
        user = json.load(f)
    defaults.update(user)
    return defaults


def parse_args():
    """Parse command-line arguments for the daemon."""
    parser = argparse.ArgumentParser(description="Eye Protector background daemon")
    parser.add_argument(
        "--config",
        default=str(CONFIG_PATH),
        help=f"Path to settings.json (default: {CONFIG_PATH})",
    )
    return parser.parse_args()


def main():
    """Main entry point: load config and start the daemon."""
    args = parse_args()
    settings = load_settings(args.config)
    log.info(
        "Config: work=%dmin  break=%ds  postpone=%dmin",
        settings["work_minutes"],
        settings["break_seconds"],
        settings["postpone_minutes"],
    )
    daemon = EyeProtectorDaemon(settings)
    daemon.run()


if __name__ == "__main__":
    main()
