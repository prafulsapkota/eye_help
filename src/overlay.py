#!/usr/bin/env python3
"""
Eye Protector Overlay Window.

Displays a fullscreen blocking overlay that forces the user to look away
from the screen for the configured break duration. Uses GTK4 on Wayland/X11.

This script is invoked as a subprocess by the daemon. It receives its
configuration via command-line arguments and communicates status back
via exit codes.

Exit codes:
    0  -- break completed normally (timer ran to zero)
    1  -- postpone requested by user (and postpone is still available)
    2  -- error / unexpected close

Usage:
    overlay.py --break-seconds N [--allow-postpone] [--bg COLOR] [--fg COLOR]
"""

import sys
import os
import argparse
import threading

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gtk, Gdk, GLib


# ---------------------------------------------------------------------------
# CSS styling for the overlay
# ---------------------------------------------------------------------------

CSS_TEMPLATE = """
window {{
    background-color: {bg};
}}

#main-box {{
    background-color: {bg};
}}

#eye-icon {{
    font-size: 96px;
    color: {accent};
    margin-bottom: 16px;
}}

#headline {{
    font-size: 36px;
    font-weight: bold;
    color: {fg};
    margin-bottom: 8px;
}}

#subtext {{
    font-size: 20px;
    color: {fg_dim};
    margin-bottom: 40px;
}}

#countdown-label {{
    font-size: 96px;
    font-weight: bold;
    color: {accent};
    font-family: monospace;
    margin-bottom: 8px;
}}

#timer-desc {{
    font-size: 16px;
    color: {fg_dim};
    margin-bottom: 48px;
}}

#tip-label {{
    font-size: 15px;
    color: {fg_dim};
    font-style: italic;
    margin-bottom: 56px;
}}

#postpone-btn {{
    background-color: transparent;
    border: 1px solid {fg_dim};
    color: {fg_dim};
    border-radius: 6px;
    padding: 8px 24px;
    font-size: 14px;
    min-width: 180px;
}}

#postpone-btn:hover {{
    border-color: {fg};
    color: {fg};
}}
"""


class OverlayWindow(Gtk.ApplicationWindow):
    """
    Full-screen blocking overlay window.

    Shows a countdown timer and instructs the user to look away.
    Cannot be closed until the timer expires, except via the
    one-time postpone button (if enabled).
    """

    TIPS = [
        "Focus on something 20 feet away.",
        "Blink slowly and let your eyes relax.",
        "Look out a window at a distant object.",
        "Close your eyes gently for a moment.",
        "Roll your eyes slowly in a circle.",
        "Let your eyes rest — they work hard for you.",
    ]

    def __init__(
        self,
        app,
        break_seconds,
        allow_postpone,
        bg_color,
        fg_color,
        accent_color,
    ):
        """
        Initialise the overlay window.

        Args:
            app: The parent Gtk.Application instance.
            break_seconds: Total seconds the break lasts.
            allow_postpone: Whether to show the postpone button.
            bg_color: Background hex color string.
            fg_color: Foreground text hex color string.
            accent_color: Accent/highlight hex color string.
        """
        super().__init__(application=app)

        self._break_seconds = break_seconds
        self._remaining = break_seconds
        self._allow_postpone = allow_postpone
        self._postponed = False
        self._exit_code = 0
        self._tip_index = 0

        self._apply_css(bg_color, fg_color, accent_color)
        self._build_ui(bg_color, fg_color, accent_color)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _apply_css(self, bg, fg, accent):
        """Load and apply the CSS stylesheet to the display."""
        # Derive a dimmed foreground (75% opacity approximation via alpha blend)
        fg_dim = self._dim_color(fg, bg, 0.55)

        css = CSS_TEMPLATE.format(
            bg=bg,
            fg=fg,
            fg_dim=fg_dim,
            accent=accent,
        )
        provider = Gtk.CssProvider()
        provider.load_from_data(css.encode())
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _dim_color(self, fg_hex, bg_hex, alpha):
        """
        Blend fg_hex onto bg_hex at given alpha to produce a dimmed color.

        Args:
            fg_hex: Foreground hex color e.g. '#e0e8ff'.
            bg_hex: Background hex color e.g. '#0a0a1a'.
            alpha: Blend factor 0.0 (all bg) to 1.0 (all fg).

        Returns:
            Hex color string like '#7a8eaa'.
        """
        def parse(h):
            h = h.lstrip("#")
            return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

        fr, fg_c, fb = parse(fg_hex)
        br, bg_c, bb = parse(bg_hex)
        r = int(br + (fr - br) * alpha)
        g = int(bg_c + (fg_c - bg_c) * alpha)
        b = int(bb + (fb - bb) * alpha)
        return f"#{r:02x}{g:02x}{b:02x}"

    def _build_ui(self, bg, fg, accent):
        """Assemble all widgets into the window layout."""
        self.set_title("Eye Protector")
        self.set_decorated(False)
        self.fullscreen()
        # Block all close attempts — window is modal to itself
        self.connect("close-request", self._on_close_request)

        # Intercept keyboard: block Escape, Alt+F4, Super, etc.
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        # Root box
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.set_name("main-box")
        root.set_halign(Gtk.Align.CENTER)
        root.set_valign(Gtk.Align.CENTER)
        root.set_spacing(0)
        self.set_child(root)

        # Eye emoji / icon
        eye = Gtk.Label(label="👁")
        eye.set_name("eye-icon")
        root.append(eye)

        # Main heading
        headline = Gtk.Label(label="Time to rest your eyes")
        headline.set_name("headline")
        root.append(headline)

        # Sub-heading
        subtext = Gtk.Label(label="Look away from the screen")
        subtext.set_name("subtext")
        root.append(subtext)

        # Big countdown number
        self._countdown_label = Gtk.Label(label=self._format_seconds(self._remaining))
        self._countdown_label.set_name("countdown-label")
        root.append(self._countdown_label)

        # Timer description
        timer_desc = Gtk.Label(label="seconds remaining")
        timer_desc.set_name("timer-desc")
        root.append(timer_desc)

        # Rotating tip
        self._tip_label = Gtk.Label(label=self.TIPS[0])
        self._tip_label.set_name("tip-label")
        root.append(self._tip_label)

        # Postpone button (only shown if allowed)
        if self._allow_postpone:
            self._postpone_btn = Gtk.Button(label="Postpone 5 min  (one-time)")
            self._postpone_btn.set_name("postpone-btn")
            self._postpone_btn.set_halign(Gtk.Align.CENTER)
            self._postpone_btn.connect("clicked", self._on_postpone_clicked)
            root.append(self._postpone_btn)

        # Start the per-second tick
        GLib.timeout_add(1000, self._tick)
        # Rotate tip every 6 seconds
        GLib.timeout_add(6000, self._rotate_tip)

    # ------------------------------------------------------------------
    # Timer logic
    # ------------------------------------------------------------------

    def _format_seconds(self, secs):
        """Format an integer number of seconds as MM:SS string."""
        m, s = divmod(max(0, secs), 60)
        if m:
            return f"{m:02d}:{s:02d}"
        return f"{s:02d}"

    def _tick(self):
        """
        Called every second by GLib.timeout_add.

        Decrements the countdown and closes the window when done.

        Returns:
            True to keep the timeout alive, False to cancel it.
        """
        self._remaining -= 1
        self._countdown_label.set_label(self._format_seconds(self._remaining))

        if self._remaining <= 0:
            # Break complete — exit with code 0
            self._exit_code = 0
            self.get_application().quit()
            return False

        return True

    def _rotate_tip(self):
        """Rotate through the tips list every 6 seconds."""
        self._tip_index = (self._tip_index + 1) % len(self.TIPS)
        self._tip_label.set_label(self.TIPS[self._tip_index])
        return True

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_close_request(self, _window):
        """
        Block all window-close attempts (X button, Alt+F4, etc.).

        Returns True to swallow the event and prevent closing.
        """
        if self._postponed or self._remaining <= 0:
            return False
        # Block close
        return True

    def _on_key_pressed(self, _ctrl, keyval, _keycode, _state):
        """
        Intercept key presses to block escape and window manager shortcuts.

        Returns True to consume (block) the event.
        """
        # Block Escape, F4 (Alt+F4 shortcut), and Super key
        blocked = {
            Gdk.KEY_Escape,
            Gdk.KEY_F4,
            Gdk.KEY_Super_L,
            Gdk.KEY_Super_R,
        }
        return keyval in blocked

    def _on_postpone_clicked(self, _btn):
        """
        Handle the one-time postpone button click.

        Removes the button so it cannot be used again in this break
        session, then exits with code 1 (postpone signal to daemon).
        """
        self._postponed = True
        # Remove button so it can't be double-clicked
        self._postpone_btn.set_sensitive(False)
        self._postpone_btn.set_label("Postponing…")
        self._exit_code = 1
        # Small delay so the user sees the label change
        GLib.timeout_add(400, lambda: self.get_application().quit() or False)


class OverlayApp(Gtk.Application):
    """
    Gtk.Application wrapper for the eye protector overlay.

    Receives configuration via args and exits with appropriate code.
    """

    def __init__(self, args):
        """
        Initialise the application.

        Args:
            args: Parsed argparse.Namespace with overlay parameters.
        """
        super().__init__(application_id="com.eyeprotector.overlay")
        self._args = args
        self._window = None

    def do_activate(self):
        """Create and present the overlay window."""
        self._window = OverlayWindow(
            app=self,
            break_seconds=self._args.break_seconds,
            allow_postpone=self._args.allow_postpone,
            bg_color=self._args.bg,
            fg_color=self._args.fg,
            accent_color=self._args.accent,
        )
        self._window.present()

    def get_exit_code(self):
        """Return the exit code set by the overlay window."""
        if self._window:
            return self._window._exit_code
        return 2


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def parse_args():
    """Parse command-line arguments for the overlay script."""
    parser = argparse.ArgumentParser(description="Eye protector fullscreen overlay")
    parser.add_argument(
        "--break-seconds",
        type=int,
        default=30,
        help="Duration of the break in seconds (default: 30)",
    )
    parser.add_argument(
        "--allow-postpone",
        action="store_true",
        default=False,
        help="Show the one-time postpone button",
    )
    parser.add_argument("--bg", default="#0a0a1a", help="Background color")
    parser.add_argument("--fg", default="#e0e8ff", help="Foreground text color")
    parser.add_argument("--accent", default="#4a90e2", help="Accent color")
    return parser.parse_args()


def main():
    """Main entry point: parse args, run GTK app, exit with correct code."""
    args = parse_args()
    app = OverlayApp(args)
    app.run([])
    sys.exit(app.get_exit_code())


if __name__ == "__main__":
    main()
