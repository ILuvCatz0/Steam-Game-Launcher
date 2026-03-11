# SPDX-License-Identifier: GPL-3.0-or-later
"""Game card widget - shows cover art + title + launch/stop button."""

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gdk, GLib, Gio
import subprocess
import os
import signal
import json
import shutil
from pathlib import Path

from .steam_parser import SteamGame
from .cover_art import fetch_cover_async, CACHE_DIR


CARD_WIDTH  = 200
CARD_HEIGHT = 94
PLACEHOLDER_ICON = "applications-games-symbolic"
POLL_INTERVAL_MS = 2000

OVERRIDES_FILE = Path.home() / ".config/steamlauncher/overrides.json"


def _load_overrides() -> dict:
    try:
        return json.loads(OVERRIDES_FILE.read_text())
    except Exception:
        return {}

def _save_overrides(data: dict):
    OVERRIDES_FILE.parent.mkdir(parents=True, exist_ok=True)
    OVERRIDES_FILE.write_text(json.dumps(data, indent=2))


class GameCard(Gtk.Box):

    def __init__(self, game: SteamGame):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.game = game
        self._cover_loaded = False
        self._is_running = False
        self._poll_source_id = None

        self.add_css_class("game-card")
        self.set_size_request(CARD_WIDTH, -1)

        # ── Cover overlay ────────────────────────────────────────────────
        self._cover_overlay = Gtk.Overlay()
        self._cover_overlay.set_size_request(CARD_WIDTH, CARD_HEIGHT)
        self._cover_overlay.add_css_class("transparent-bg")

        # Stack: real cover vs placeholder icon
        self._cover_stack = Gtk.Stack()
        self._cover_stack.set_size_request(CARD_WIDTH, CARD_HEIGHT)
        self._cover_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._cover_stack.set_transition_duration(150)
        self._cover_overlay.set_child(self._cover_stack)

        self._picture = Gtk.Picture()
        self._picture.set_size_request(CARD_WIDTH, CARD_HEIGHT)
        self._picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._picture.add_css_class("cover-art")
        self._cover_stack.add_named(self._picture, "cover")

        self._placeholder = Gtk.Image.new_from_icon_name(PLACEHOLDER_ICON)
        self._placeholder.set_pixel_size(48)
        self._placeholder.set_size_request(CARD_WIDTH, CARD_HEIGHT)
        self._placeholder.add_css_class("cover-art")
        self._cover_stack.add_named(self._placeholder, "placeholder")
        self._cover_stack.set_visible_child_name("placeholder")

        # ── Running dot (top-right) ───────────────────────────────────────
        self._running_dot = Gtk.Box()
        self._running_dot.set_size_request(10, 10)
        self._running_dot.set_halign(Gtk.Align.END)
        self._running_dot.set_valign(Gtk.Align.START)
        self._running_dot.set_margin_top(6)
        self._running_dot.set_margin_end(6)
        self._running_dot.add_css_class("running-dot")
        self._running_dot.set_visible(False)
        self._cover_overlay.add_overlay(self._running_dot)

        # ── ⋯ menu button (top-left, shown on hover) ─────────────────────
        self._menu_btn = Gtk.MenuButton()
        self._menu_btn.set_icon_name("view-more-symbolic")
        self._menu_btn.add_css_class("card-menu-btn")
        self._menu_btn.set_halign(Gtk.Align.START)
        self._menu_btn.set_valign(Gtk.Align.START)
        self._menu_btn.set_margin_top(4)
        self._menu_btn.set_margin_start(4)
        self._menu_btn.set_visible(False)
        self._menu_btn.set_popover(self._build_context_menu())
        self._cover_overlay.add_overlay(self._menu_btn)

        # ── Hover overlay (launch / stop button at bottom) ────────────────
        self._hover_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._hover_box.set_valign(Gtk.Align.END)
        self._hover_box.add_css_class("cover-hover-overlay")

        self._action_btn = Gtk.Button(label="\u25b6  Launch")
        self._action_btn.add_css_class("suggested-action")
        self._action_btn.add_css_class("launch-btn")
        self._action_btn.set_margin_start(6)
        self._action_btn.set_margin_end(6)
        self._action_btn.set_margin_bottom(6)
        self._action_btn.connect("clicked", self._on_action_btn)
        self._hover_box.append(self._action_btn)

        self._cover_overlay.add_overlay(self._hover_box)
        self._hover_box.set_visible(False)

        # Hover detection
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self._on_enter)
        motion.connect("leave", self._on_leave)
        self._cover_overlay.add_controller(motion)

        # Keyboard
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key)
        self.add_controller(key_ctrl)
        self.set_focusable(True)

        self.append(self._cover_overlay)

        # ── Title ─────────────────────────────────────────────────────────
        title = Gtk.Label(label=game.name)
        title.set_max_width_chars(16)
        title.set_ellipsize(3)
        title.set_wrap(False)
        title.set_xalign(0.5)
        title.add_css_class("game-title")
        self.append(title)

        self._load_cover()
        self._start_polling()

    # ── Context menu ──────────────────────────────────────────────────────

    def _build_context_menu(self) -> Gtk.PopoverMenu:
        menu = Gio.Menu()
        menu.append("Set Cover Art\u2026", "card.set-cover")
        menu.append("Reset Cover Art", "card.reset-cover")
        menu.append("Hide from Launcher", "card.hide")

        group = Gio.SimpleActionGroup()

        a = Gio.SimpleAction.new("set-cover", None)
        a.connect("activate", lambda *_: self._pick_cover())
        group.add_action(a)

        a = Gio.SimpleAction.new("reset-cover", None)
        a.connect("activate", lambda *_: self._reset_cover())
        group.add_action(a)

        a = Gio.SimpleAction.new("hide", None)
        a.connect("activate", lambda *_: self._confirm_hide())
        group.add_action(a)

        self.insert_action_group("card", group)

        popover = Gtk.PopoverMenu.new_from_model(menu)
        popover.set_has_arrow(True)
        return popover

    # ── Cover picker ──────────────────────────────────────────────────────

    def _pick_cover(self):
        dialog = Gtk.FileDialog()
        dialog.set_title("Choose Cover Art")

        img_filter = Gtk.FileFilter()
        img_filter.set_name("Images")
        for mime in ("image/jpeg", "image/png", "image/webp", "image/gif"):
            img_filter.add_mime_type(mime)

        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(img_filter)
        dialog.set_filters(filters)

        root = self.get_root()
        dialog.open(root, None, self._on_cover_picked)

    def _on_cover_picked(self, dialog, result):
        try:
            f = dialog.open_finish(result)
            if f:
                self._apply_custom_cover(f.get_path())
        except Exception:
            pass

    def _apply_custom_cover(self, path: str):
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        ext = Path(path).suffix or ".jpg"
        dest = CACHE_DIR / f"{self.game.app_id}_custom{ext}"
        shutil.copy2(path, dest)

        overrides = _load_overrides()
        overrides.setdefault(self.game.app_id, {})["cover"] = str(dest)
        _save_overrides(overrides)

        self._set_cover_from_path(str(dest))
        self._show_toast("Cover art updated")

    def _reset_cover(self):
        overrides = _load_overrides()
        if self.game.app_id in overrides:
            overrides[self.game.app_id].pop("cover", None)
            if not overrides[self.game.app_id]:
                del overrides[self.game.app_id]
            _save_overrides(overrides)

        for f in CACHE_DIR.glob(f"{self.game.app_id}_custom.*"):
            f.unlink(missing_ok=True)

        self._set_placeholder()
        fetch_cover_async(self.game.app_id, self._on_cover_fetched)
        self._show_toast("Cover art reset")

    # ── Hide ──────────────────────────────────────────────────────────────

    def _confirm_hide(self):
        dialog = Adw.AlertDialog(
            heading="Hide Game?",
            body=f"\u201c{self.game.name}\u201d will be hidden. Restore it by removing its entry from ~/.config/steamlauncher/overrides.json.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("hide", "Hide")
        dialog.set_response_appearance("hide", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_hide_response)
        root = self.get_root()
        dialog.present(root if isinstance(root, Gtk.Window) else None)

    def _on_hide_response(self, dialog, response):
        if response != "hide":
            return
        overrides = _load_overrides()
        overrides.setdefault(self.game.app_id, {})["hidden"] = True
        _save_overrides(overrides)
        self.set_visible(False)
        # Tell window to redo layout
        parent = self.get_parent()
        while parent:
            if hasattr(parent, "_relayout"):
                parent._relayout()
                break
            parent = parent.get_parent()

    # ── Cover art loading ─────────────────────────────────────────────────

    def _load_cover(self):
        # Custom override takes priority
        overrides = _load_overrides()
        custom = overrides.get(self.game.app_id, {}).get("cover")
        if custom and os.path.exists(custom):
            self._set_cover_from_path(custom)
            return

        if self.game.cover_path and os.path.exists(self.game.cover_path):
            self._set_cover_from_path(self.game.cover_path)
        else:
            self._set_placeholder()
            fetch_cover_async(self.game.app_id, self._on_cover_fetched)

    def _set_cover_from_path(self, path: str):
        try:
            self._picture.set_filename(path)
            self._cover_stack.set_visible_child_name("cover")
            self._cover_loaded = True
        except Exception:
            self._set_placeholder()

    def _set_placeholder(self):
        self._cover_stack.set_visible_child_name("placeholder")

    def _on_cover_fetched(self, app_id: str, path):
        if path:
            self._set_cover_from_path(path)

    # ── Running state detection via Steam lock file ───────────────────────

    def _lock_file_path(self) -> Path:
        return Path(self.game.library_path) / f"{self.game.app_id}.lock"

    def _check_running(self) -> bool:
        return self._lock_file_path().exists()

    def _start_polling(self):
        self._poll_source_id = GLib.timeout_add(POLL_INTERVAL_MS, self._poll_running)

    def _poll_running(self) -> bool:
        running = self._check_running()
        if running != self._is_running:
            self._is_running = running
            self._update_running_ui()
        return True

    def _update_running_ui(self):
        self._running_dot.set_visible(self._is_running)
        if self._is_running:
            self._action_btn.set_label("\u25a0  Force Stop")
            self._action_btn.remove_css_class("suggested-action")
            self._action_btn.add_css_class("destructive-action")
        else:
            self._action_btn.set_label("\u25b6  Launch")
            self._action_btn.remove_css_class("destructive-action")
            self._action_btn.add_css_class("suggested-action")

    # ── Hover / keyboard ──────────────────────────────────────────────────

    def _on_enter(self, controller, x, y):
        self._hover_box.set_visible(True)
        self._menu_btn.set_visible(True)

    def _on_leave(self, controller):
        self._hover_box.set_visible(False)
        if not self._menu_btn.get_popover().get_visible():
            self._menu_btn.set_visible(False)

    def _on_key(self, controller, keyval, keycode, state):
        if keyval in (Gdk.KEY_Return, Gdk.KEY_space):
            if self._is_running:
                self._confirm_force_stop()
            else:
                self._launch_game()
            return True
        return False

    # ── Actions ───────────────────────────────────────────────────────────

    def _on_action_btn(self, button):
        if self._is_running:
            self._confirm_force_stop()
        else:
            self._launch_game()

    def _launch_game(self):
        self._show_toast(f"Starting {self.game.name}\u2026")
        import threading
        threading.Thread(target=self._launch_thread, daemon=True).start()

    def _launch_thread(self):
        """
        Ensure Steam is running in silent mode, then launch the game.
        - If Steam isn't running: start it with -silent, wait for ready, launch.
        - If Steam is already running: launch directly via -applaunch.
        """
        import time
        import shutil

        steam_bin = shutil.which("steam") or "/usr/bin/steam"
        steam_pid_file = Path.home() / ".steam/steam.pid"

        def steam_is_running() -> bool:
            if not steam_pid_file.exists():
                return False
            try:
                pid = int(steam_pid_file.read_text().strip())
                # Check if process is actually alive
                os.kill(pid, 0)
                return True
            except (ValueError, ProcessLookupError, PermissionError):
                return False

        if steam_is_running():
            # Steam already running — launch directly, no restart needed
            pass
        else:
            # Kill any zombie Steam processes
            subprocess.run(["pkill", "-x", "steam"], capture_output=True)
            time.sleep(1.0)

            # Start Steam silently
            subprocess.Popen(
                [steam_bin, "-silent"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )

            # Wait for Steam to be ready
            for _ in range(30):
                time.sleep(0.5)
                if steam_is_running():
                    break

            # Extra grace period for IPC
            time.sleep(1.0)

        # Launch the game
        try:
            subprocess.Popen(
                [steam_bin, "-silent", "-applaunch", self.game.app_id],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
        except Exception as e:
            GLib.idle_add(self._show_toast, f"Failed to launch: {e}")

    def _confirm_force_stop(self):
        dialog = Adw.AlertDialog(
            heading="Force Stop Game?",
            body=f"\u201c{self.game.name}\u201d will be terminated immediately. Unsaved progress may be lost.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("stop", "Force Stop")
        dialog.set_response_appearance("stop", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_force_stop_response)
        root = self.get_root()
        dialog.present(root if isinstance(root, Gtk.Window) else None)

    def _on_force_stop_response(self, dialog, response):
        if response != "stop":
            return
        self._force_stop()

    def _force_stop(self):
        app_id = self.game.app_id
        killed = False
        try:
            lock = str(self._lock_file_path())
            result = subprocess.run(
                ["lsof", "-t", lock],
                capture_output=True, text=True, timeout=5
            )
            pids = [int(p) for p in result.stdout.split() if p.strip().isdigit()]
            for pid in pids:
                try:
                    os.kill(pid, signal.SIGTERM)
                    killed = True
                except ProcessLookupError:
                    pass
            if killed:
                def sigkill_remaining():
                    for pid in pids:
                        try:
                            os.kill(pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    return False
                GLib.timeout_add_seconds(3, sigkill_remaining)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            killed = False

        if not killed:
            try:
                subprocess.Popen(
                    ["xdg-open", f"steam://forcestopapp/{app_id}"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception as e:
                self._show_toast(f"Could not stop game: {e}")

    # ── Helpers ───────────────────────────────────────────────────────────

    def _show_toast(self, msg: str):
        toast = Adw.Toast(title=msg)
        toast.set_timeout(3)
        widget = self.get_parent()
        while widget:
            if isinstance(widget, Adw.ToastOverlay):
                widget.add_toast(toast)
                return
            widget = widget.get_parent()

    def do_unrealize(self):
        if self._poll_source_id is not None:
            GLib.source_remove(self._poll_source_id)
            self._poll_source_id = None
        Gtk.Box.do_unrealize(self)
