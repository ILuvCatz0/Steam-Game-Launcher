# SPDX-License-Identifier: GPL-3.0-or-later
"""Main application window."""

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib

from .steam_parser import SteamGame, discover_games
from .game_card import GameCard, CARD_WIDTH

GAP = 4
MARGIN = 8


class SteamLauncherWindow(Adw.ApplicationWindow):

    def __init__(self, app):
        super().__init__(application=app)
        self.set_title("Steam Launcher")
        self.set_default_size(1100, 720)

        self._all_games: list[SteamGame] = []
        self._search_text = ""
        self._sort_mode = "name"
        self._cards: list[GameCard] = []

        self._build_ui()
        self._load_games()

        # Relayout when window is resized by the user
        self.connect("notify::default-width", lambda *_: self._relayout())
        self.connect("map", lambda *_: GLib.timeout_add(100, self._relayout))
        # Relayout when fullscreened, maximized, or restored
        self.connect("notify::fullscreened", self._on_window_state_change)
        self.connect("notify::maximized", self._on_window_state_change)

    def _build_ui(self):
        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)

        toolbar_view = Adw.ToolbarView()
        self._toast_overlay.set_child(toolbar_view)

        # Header
        header = Adw.HeaderBar()
        header.set_centering_policy(Adw.CenteringPolicy.STRICT)

        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Search games\u2026")
        self._search_entry.set_hexpand(True)
        self._search_entry.set_size_request(300, -1)
        self._search_entry.connect("search-changed", self._on_search_changed)
        header.set_title_widget(self._search_entry)

        sort_btn = Gtk.MenuButton()
        sort_btn.set_icon_name("view-sort-ascending-symbolic")
        sort_btn.set_tooltip_text("Sort games")
        sort_menu = Gtk.PopoverMenu.new_from_model(self._build_sort_menu())
        sort_btn.set_popover(sort_menu)
        header.pack_end(sort_btn)

        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_btn.set_tooltip_text("Rescan Steam library")
        refresh_btn.connect("clicked", lambda _: self._load_games())
        header.pack_end(refresh_btn)

        toolbar_view.add_top_bar(header)

        # Count label
        self._count_label = Gtk.Label()
        self._count_label.add_css_class("dim-label")
        self._count_label.set_margin_top(4)
        self._count_label.set_margin_bottom(4)
        self._count_label.set_visible(False)

        # ScrolledWindow -> Fixed canvas
        self._scroll = Gtk.ScrolledWindow()
        self._scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scroll.set_vexpand(True)
        self._scroll.set_hexpand(True)

        self._fixed = Gtk.Fixed()
        self._fixed.set_hexpand(True)
        self._scroll.set_child(self._fixed)

        # Status / spinner
        self._status_page = Adw.StatusPage()
        self._status_page.set_icon_name("applications-games-symbolic")
        self._status_page.set_title("No Games Found")
        self._status_page.set_description(
            "Make sure Steam is installed and has games in its library."
        )

        self._spinner = Gtk.Spinner()
        self._spinner.set_size_request(48, 48)
        self._spinner.set_halign(Gtk.Align.CENTER)
        self._spinner.set_valign(Gtk.Align.CENTER)
        self._spinner.set_vexpand(True)

        self._stack = Gtk.Stack()
        self._stack.add_named(self._spinner, "loading")
        self._stack.add_named(self._scroll, "games")
        self._stack.add_named(self._status_page, "empty")
        self._stack.set_visible_child_name("loading")

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.append(self._count_label)
        outer.append(self._stack)
        toolbar_view.set_content(outer)

    def _build_sort_menu(self):
        from gi.repository import Gio
        menu = Gio.Menu()
        menu.append("Name (A\u2013Z)", "app.sort-name")
        menu.append("Recently Played", "app.sort-recent")
        return menu

    # ── Loading ──────────────────────────────────────────────────────────

    def _load_games(self):
        self._stack.set_visible_child_name("loading")
        self._spinner.start()
        import threading
        threading.Thread(target=self._discover_thread, daemon=True).start()

    def _discover_thread(self):
        games = discover_games()
        GLib.idle_add(self._on_games_loaded, games)

    def _on_games_loaded(self, games: list[SteamGame]):
        self._spinner.stop()
        self._all_games = games

        for card in self._cards:
            self._fixed.remove(card)
        self._cards.clear()

        if not games:
            self._stack.set_visible_child_name("empty")
            return

        for game in self._sorted(games):
            card = GameCard(game)
            self._fixed.put(card, 0, 0)
            self._cards.append(card)

        self._stack.set_visible_child_name("games")
        self._apply_filter_and_layout()

        # Belt-and-suspenders: redo layout 300ms later once GTK has fully painted
        GLib.timeout_add(800, self._relayout)

    # ── Layout ───────────────────────────────────────────────────────────

    def _on_window_state_change(self, *_):
        # Wait two frames for GTK to finish resizing before relaying out
        GLib.timeout_add(150, self._relayout)

    def _get_usable_width(self) -> int:
        """
        Get the actual usable pixel width for the card grid.
        Tries several sources in order of reliability.
        """
        # 1. Scroll widget allocated width (most accurate once painted)
        w = self._scroll.get_allocated_width()
        if w > 1:
            return w
        # 2. Window allocated width
        w = self.get_allocated_width()
        if w > 1:
            return w
        # 3. Window default-width property (set at construction)
        w = self.get_default_size()[0]
        if w > 1:
            return w
        return 1100  # absolute fallback

    def _relayout(self) -> bool:
        """Position all visible cards in a tight left-aligned grid."""
        if not self._cards:
            return False

        available = self._get_usable_width() - MARGIN * 2
        cols = max(1, (available + GAP) // (CARD_WIDTH + GAP))
        card_h = 94 + 26  # banner + label

        x0 = MARGIN
        x, y = x0, MARGIN
        col = 0

        for card in self._cards:
            if not card.get_visible():
                continue
            self._fixed.move(card, x, y)
            col += 1
            if col >= cols:
                col = 0
                x = x0
                y += card_h + GAP
            else:
                x += CARD_WIDTH + GAP

        visible_n = sum(1 for c in self._cards if c.get_visible())
        rows = max(1, -(-visible_n // cols))
        self._fixed.set_size_request(available, rows * (card_h + GAP) + MARGIN)
        return False  # don't repeat if called from timeout_add

    # ── Filter / sort ────────────────────────────────────────────────────

    def _apply_filter_and_layout(self):
        query = self._search_text
        for card in self._cards:
            card.set_visible(not query or query in card.game.name.lower())
        self._relayout()
        self._update_count_label()

    def _sorted(self, games):
        if self._sort_mode == "recent":
            return sorted(games, key=lambda g: g.last_played, reverse=True)
        return sorted(games, key=lambda g: g.name.lower())

    def _resort(self):
        order = {g.app_id: i for i, g in enumerate(
            self._sorted([c.game for c in self._cards])
        )}
        self._cards.sort(key=lambda c: order.get(c.game.app_id, 0))
        self._relayout()

    def _on_search_changed(self, entry):
        self._search_text = entry.get_text().lower().strip()
        self._apply_filter_and_layout()

    def set_sort_mode(self, mode: str):
        self._sort_mode = mode
        self._resort()

    def _update_count_label(self):
        if not self._all_games:
            self._count_label.set_visible(False)
            return
        visible = sum(1 for c in self._cards if c.get_visible())
        total = len(self._all_games)
        if self._search_text:
            self._count_label.set_text(f"  {visible} of {total} games")
        else:
            self._count_label.set_text(f"  {total} games")
        self._count_label.set_visible(True)
