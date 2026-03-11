# SPDX-License-Identifier: GPL-3.0-or-later
"""Adw.Application subclass - wires together actions, CSS, and the window."""

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gio, GLib

import os
from pathlib import Path


class SteamLauncherApp(Adw.Application):

    def __init__(self):
        super().__init__(
            application_id="io.github.steamlauncher",
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self.connect("activate", self._on_activate)

        # Sort actions
        self._add_action("sort-name", self._on_sort_name)
        self._add_action("sort-recent", self._on_sort_recent)
        self._add_action("quit", lambda *_: self.quit())

        # Keyboard shortcut: Ctrl+Q to quit
        self.set_accels_for_action("app.quit", ["<primary>q"])
        # Ctrl+F to focus search (handled in window via shortcut controller)

    def _add_action(self, name: str, callback):
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", callback)
        self.add_action(action)

    def _on_activate(self, app):
        self._load_css()

        from .window import SteamLauncherWindow
        win = SteamLauncherWindow(self)
        self._window = win
        win.present()

    def _load_css(self):
        css_provider = Gtk.CssProvider()
        css_path = Path(__file__).parent / "style.css"
        if css_path.exists():
            css_provider.load_from_path(str(css_path))
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(
                display,
                css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

    def _on_sort_name(self, action, param):
        if hasattr(self, "_window"):
            self._window.set_sort_mode("name")

    def _on_sort_recent(self, action, param):
        if hasattr(self, "_window"):
            self._window.set_sort_mode("recent")
