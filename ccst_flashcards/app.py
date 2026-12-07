"""GTK4 + Libadwaita desktop GUI for Cisco CCST Networking (100-150) flashcards."""

from __future__ import annotations

import random
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

from . import __version__  # noqa: E402
from .model import (  # noqa: E402
    DOMAINS,
    STUDY_MODES,
    CardProgress,
    Flashcard,
    ProgressStore,
    build_deck,
    load_cards,
    present_options,
    summarize_stats,
)

APP_ID = "dev.omen.CcstFlashcards"
OPTION_LETTERS = ("A", "B", "C", "D")


class FlashcardWindow(Adw.ApplicationWindow):
    """Main study window presenting flashcards, 4 options, and live stats."""

    def __init__(
        self,
        application: Adw.Application,
        cards: list[Flashcard],
        store: ProgressStore,
    ) -> None:
        super().__init__(application=application)
        self.set_title("Cisco CCST Networking Flashcards")
        self.set_default_size(940, 760)
        self.set_size_request(620, 560)

        self.all_cards = cards
        self.store = store
        self.progress_map = self.store.get_all_progress()

        self.domain_filter = "ALL"
        self.study_mode = "all"
        self.search_query = ""
        self.shuffle_deck = False
        self.shuffle_options = True
        self.rng = random.Random()

        self.deck: list[Flashcard] = []
        self.current_index = 0
        self.display_options: tuple[str, str, str, str] = ("", "", "", "")
        self.display_correct_index = 0
        self.answered_this_view = False
        self.selected_this_view: int | None = None
        self.session_answered = 0
        self.session_correct = 0

        self._theme_mode = 0  # 0=System, 1=Dark, 2=Light

        self._build_ui()
        self._bind_shortcuts()
        self._rebuild_deck(reset_index=True)

    def _build_ui(self) -> None:
        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        toolbar_view = Adw.ToolbarView()
        self.toast_overlay.set_child(toolbar_view)

        # Header Bar
        header = Adw.HeaderBar()
        self.window_title = Adw.WindowTitle(
            title="Cisco CCST Networking (100-150)",
            subtitle="300 Flashcards",
        )
        header.set_title_widget(self.window_title)

        # Left header buttons
        stats_btn = Gtk.Button(label="Domains & Stats")
        stats_btn.set_tooltip_text("View progress across all 6 CCST domains (Ctrl+D)")
        stats_btn.connect("clicked", self._on_open_stats_dialog)
        header.pack_start(stats_btn)

        self.shuffle_deck_btn = Gtk.ToggleButton(label="Shuffle Deck")
        self.shuffle_deck_btn.set_tooltip_text("Randomize flashcard order (S)")
        self.shuffle_deck_btn.connect("toggled", self._on_shuffle_deck_toggled)
        header.pack_start(self.shuffle_deck_btn)

        # Right header buttons
        menu_btn = Gtk.MenuButton()
        menu_btn.set_icon_name("open-menu-symbolic")
        menu_btn.set_tooltip_text("Application menu")
        menu_btn.set_menu_model(self._build_app_menu())
        header.pack_end(menu_btn)

        self.theme_btn = Gtk.Button(label="Theme: Auto")
        self.theme_btn.set_tooltip_text("Cycle light/dark/system theme")
        self.theme_btn.connect("clicked", self._on_cycle_theme)
        header.pack_end(self.theme_btn)

        self.search_toggle_btn = Gtk.ToggleButton()
        self.search_toggle_btn.set_icon_name("system-search-symbolic")
        self.search_toggle_btn.set_tooltip_text("Search cards by keyword or ID (Ctrl+F)")
        header.pack_end(self.search_toggle_btn)

        self.shuffle_opts_btn = Gtk.ToggleButton(label="Mix A-D")
        self.shuffle_opts_btn.set_active(True)
        self.shuffle_opts_btn.set_tooltip_text("Randomize A/B/C/D option order on each card")
        self.shuffle_opts_btn.connect("toggled", self._on_shuffle_opts_toggled)
        header.pack_end(self.shuffle_opts_btn)

        toolbar_view.add_top_bar(header)

        # Search bar
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search questions, commands, protocols, or card #...")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", self._on_search_changed)

        self.search_bar = Gtk.SearchBar()
        self.search_bar.set_child(self.search_entry)
        self.search_bar.connect_entry(self.search_entry)
        self.search_toggle_btn.bind_property(
            "active",
            self.search_bar,
            "search-mode-enabled",
            GObject.BindingFlags.BIDIRECTIONAL,
        )
        toolbar_view.add_top_bar(self.search_bar)

        # Main vertical content container
        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        toolbar_view.set_content(root_box)

        # Filter & progress strip
        filter_clamp = Adw.Clamp(maximum_size=900)
        filter_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        filter_box.add_css_class("filter-strip")

        controls_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

        # Domain dropdown
        domain_labels = ["All Domains (300)"]
        domain_counts = self._domain_counts()
        for dom in DOMAINS:
            domain_labels.append(f"{dom} ({domain_counts[dom]})")
        self.domain_dropdown = Gtk.DropDown.new_from_strings(domain_labels)
        self.domain_dropdown.set_hexpand(True)
        self.domain_dropdown.connect("notify::selected", self._on_domain_changed)
        controls_row.append(self.domain_dropdown)

        # Study mode dropdown
        mode_labels = [label for _, label in STUDY_MODES]
        self.mode_dropdown = Gtk.DropDown.new_from_strings(mode_labels)
        self.mode_dropdown.connect("notify::selected", self._on_mode_changed)
        controls_row.append(self.mode_dropdown)

        filter_box.append(controls_row)

        # Progress bar + counter label
        progress_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.deck_progress_bar = Gtk.ProgressBar()
        self.deck_progress_bar.set_hexpand(True)
        self.deck_progress_bar.set_valign(Gtk.Align.CENTER)
        progress_row.append(self.deck_progress_bar)

        self.deck_counter_label = Gtk.Label(label="Card 1 / 300")
        self.deck_counter_label.add_css_class("numeric")
        progress_row.append(self.deck_counter_label)
        filter_box.append(progress_row)

        filter_clamp.set_child(filter_box)
        root_box.append(filter_clamp)

        # Stack: card view vs empty state
        self.content_stack = Gtk.Stack()
        self.content_stack.set_vexpand(True)
        root_box.append(self.content_stack)

        # Scrolled flashcard stage
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)

        card_clamp = Adw.Clamp(maximum_size=880)
        card_clamp.set_margin_top(10)
        card_clamp.set_margin_bottom(14)
        card_clamp.set_margin_start(16)
        card_clamp.set_margin_end(16)

        self.card_surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.card_surface.add_css_class("flashcard-surface")

        # Card metadata badges + Flag button
        meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.domain_badge = Gtk.Label(label="1.0 Standards")
        self.domain_badge.add_css_class("pill-badge")
        self.domain_badge.add_css_class("domain-badge")
        meta_row.append(self.domain_badge)

        self.objective_badge = Gtk.Label(label="1.1 Building Blocks")
        self.objective_badge.add_css_class("pill-badge")
        self.objective_badge.add_css_class("objective-badge")
        meta_row.append(self.objective_badge)

        self.status_badge = Gtk.Label(label="New")
        self.status_badge.add_css_class("pill-badge")
        self.status_badge.add_css_class("status-new")
        meta_row.append(self.status_badge)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        meta_row.append(spacer)

        self.card_id_label = Gtk.Label(label="#1")
        self.card_id_label.add_css_class("dim-label")
        self.card_id_label.add_css_class("numeric")
        meta_row.append(self.card_id_label)

        self.flag_btn = Gtk.ToggleButton(label="☆ Flag")
        self.flag_btn.set_tooltip_text("Flag card for later review (F)")
        self._flag_handler_id = self.flag_btn.connect("toggled", self._on_flag_toggled)
        meta_row.append(self.flag_btn)

        self.card_surface.append(meta_row)

        # Question label
        self.question_label = Gtk.Label()
        self.question_label.set_wrap(True)
        self.question_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.question_label.set_xalign(0.0)
        self.question_label.set_selectable(True)
        self.question_label.add_css_class("question-title")
        self.card_surface.append(self.question_label)

        # 4 Answer option buttons
        options_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.option_buttons: list[Gtk.Button] = []
        self.option_keycaps: list[Gtk.Label] = []
        self.option_labels: list[Gtk.Label] = []
        self.option_status_labels: list[Gtk.Label] = []

        for idx in range(4):
            btn = Gtk.Button()
            btn.add_css_class("option-btn")
            btn.set_can_shrink(True)

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.set_valign(Gtk.Align.CENTER)

            keycap = Gtk.Label(label=OPTION_LETTERS[idx])
            keycap.add_css_class("option-keycap")
            keycap.set_valign(Gtk.Align.CENTER)
            row.append(keycap)

            text_lbl = Gtk.Label()
            text_lbl.set_wrap(True)
            text_lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            text_lbl.set_xalign(0.0)
            text_lbl.set_hexpand(True)
            text_lbl.add_css_class("option-label")
            row.append(text_lbl)

            status_lbl = Gtk.Label()
            status_lbl.set_valign(Gtk.Align.CENTER)
            row.append(status_lbl)

            btn.set_child(row)
            btn.connect("clicked", self._on_option_clicked, idx)

            options_box.append(btn)
            self.option_buttons.append(btn)
            self.option_keycaps.append(keycap)
            self.option_labels.append(text_lbl)
            self.option_status_labels.append(status_lbl)

        self.card_surface.append(options_box)

        # Explanation revealer
        self.explanation_revealer = Gtk.Revealer()
        self.explanation_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.explanation_revealer.set_transition_duration(180)

        self.explanation_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.explanation_box.add_css_class("explanation-box")

        self.explanation_heading = Gtk.Label()
        self.explanation_heading.set_xalign(0.0)
        self.explanation_heading.set_wrap(True)
        self.explanation_heading.add_css_class("explanation-heading")
        self.explanation_box.append(self.explanation_heading)

        self.explanation_body = Gtk.Label()
        self.explanation_body.set_xalign(0.0)
        self.explanation_body.set_wrap(True)
        self.explanation_body.set_selectable(True)
        self.explanation_body.add_css_class("explanation-body")
        self.explanation_box.append(self.explanation_body)

        self.explanation_revealer.set_child(self.explanation_box)
        self.card_surface.append(self.explanation_revealer)

        card_clamp.set_child(self.card_surface)
        scrolled.set_child(card_clamp)
        self.content_stack.add_named(scrolled, "card")

        # Empty state view
        self.empty_status = Adw.StatusPage()
        self.empty_status.set_icon_name("edit-find-symbolic")
        self.empty_status.set_title("No Matching Flashcards")
        self.empty_status.set_description(
            "Adjust your domain, study mode, or search filter to continue studying."
        )
        reset_filter_btn = Gtk.Button(label="Show All 300 Cards")
        reset_filter_btn.add_css_class("pill")
        reset_filter_btn.add_css_class("suggested-action")
        reset_filter_btn.set_halign(Gtk.Align.CENTER)
        reset_filter_btn.connect("clicked", self._on_clear_filters)
        self.empty_status.set_child(reset_filter_btn)
        self.content_stack.add_named(self.empty_status, "empty")

        # Bottom navigation bar
        nav_clamp = Adw.Clamp(maximum_size=880)
        nav_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        nav_outer.add_css_class("nav-bar")

        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

        self.prev_btn = Gtk.Button(label="← Previous")
        self.prev_btn.set_tooltip_text("Previous card (Left Arrow / P)")
        self.prev_btn.connect("clicked", lambda *_: self._navigate(-1))
        nav_row.append(self.prev_btn)

        nav_spacer_l = Gtk.Box()
        nav_spacer_l.set_hexpand(True)
        nav_row.append(nav_spacer_l)

        self.reveal_btn = Gtk.Button(label="Reveal Answer")
        self.reveal_btn.set_tooltip_text("Flip card / reveal answer without scoring (Space / R)")
        self.reveal_btn.connect("clicked", self._on_reveal_clicked)
        nav_row.append(self.reveal_btn)

        self.next_btn = Gtk.Button(label="Next Card →")
        self.next_btn.add_css_class("suggested-action")
        self.next_btn.set_tooltip_text("Next card (Right Arrow / Enter / Space after answering)")
        self.next_btn.connect("clicked", self._on_next_clicked)
        nav_row.append(self.next_btn)

        nav_outer.append(nav_row)

        hint_label = Gtk.Label(
            label="Shortcuts: 1–4 or A–D answer · Space reveal/next · ←/→ navigate · F flag · S shuffle"
        )
        hint_label.add_css_class("kbd-hint")
        hint_label.set_wrap(True)
        nav_outer.append(hint_label)

        nav_clamp.set_child(nav_outer)
        toolbar_view.add_bottom_bar(nav_clamp)

    def _build_app_menu(self) -> Gio.Menu:
        menu = Gio.Menu()
        menu.append("Domains & Study Stats", "win.show-stats")
        menu.append("Jump to Random Card", "win.random-card")
        menu.append("Reset Study Progress…", "win.reset-progress")
        menu.append("About CCST Flashcards", "win.about")

        actions = [
            ("show-stats", lambda *_: self._on_open_stats_dialog(None)),
            ("random-card", lambda *_: self._jump_random_card()),
            ("reset-progress", lambda *_: self._confirm_reset_progress()),
            ("about", lambda *_: self._show_about_dialog()),
        ]
        for name, cb in actions:
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", cb)
            self.add_action(act)
        return menu

    def _bind_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

    def _on_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if self.search_entry.has_focus():
            if keyval == Gdk.KEY_Escape:
                self.search_bar.set_search_mode(False)
                return True
            return False

        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self.search_bar.set_search_mode(True)
            self.search_entry.grab_focus()
            return True
        if ctrl and keyval in (Gdk.KEY_d, Gdk.KEY_D):
            self._on_open_stats_dialog(None)
            return True

        key_to_option = {
            Gdk.KEY_1: 0,
            Gdk.KEY_KP_1: 0,
            Gdk.KEY_a: 0,
            Gdk.KEY_A: 0,
            Gdk.KEY_2: 1,
            Gdk.KEY_KP_2: 1,
            Gdk.KEY_b: 1,
            Gdk.KEY_B: 1,
            Gdk.KEY_3: 2,
            Gdk.KEY_KP_3: 2,
            Gdk.KEY_c: 2,
            Gdk.KEY_C: 2,
            Gdk.KEY_4: 3,
            Gdk.KEY_KP_4: 3,
            Gdk.KEY_d: 3,
            Gdk.KEY_D: 3,
        }
        if keyval in key_to_option and self.deck and not self.answered_this_view:
            self._submit_answer(key_to_option[keyval])
            return True

        if keyval in (Gdk.KEY_Right, Gdk.KEY_n, Gdk.KEY_N):
            self._on_next_clicked(None)
            return True
        if keyval in (Gdk.KEY_Left, Gdk.KEY_p, Gdk.KEY_P):
            self._navigate(-1)
            return True
        if keyval in (Gdk.KEY_r, Gdk.KEY_R):
            self._on_reveal_clicked(None)
            return True
        if keyval in (Gdk.KEY_space, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if not self.answered_this_view:
                self._on_reveal_clicked(None)
            else:
                self._on_next_clicked(None)
            return True
        if keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self.flag_btn.set_active(not self.flag_btn.get_active())
            return True
        if keyval in (Gdk.KEY_s, Gdk.KEY_S):
            self.shuffle_deck_btn.set_active(not self.shuffle_deck_btn.get_active())
            return True

        return False

    def _domain_counts(self) -> dict[str, int]:
        counts = {d: 0 for d in DOMAINS}
        for c in self.all_cards:
            counts[c.domain] += 1
        return counts

    def _rebuild_deck(self, reset_index: bool = True) -> None:
        self.progress_map = self.store.get_all_progress()
        self.deck = build_deck(
            self.all_cards,
            self.progress_map,
            domain_filter=self.domain_filter,
            mode=self.study_mode,
            search_query=self.search_query,
            shuffle=self.shuffle_deck,
            rng=self.rng,
        )
        if reset_index:
            self.current_index = 0
        elif self.deck:
            self.current_index = min(self.current_index, len(self.deck) - 1)
        else:
            self.current_index = 0

        if self.study_mode in ("quick25", "exam50"):
            self.session_answered = 0
            self.session_correct = 0

        self._render_current_card()
        self._update_header_stats()

    def _render_current_card(self) -> None:
        if not self.deck:
            self.content_stack.set_visible_child_name("empty")
            self.deck_counter_label.set_label("0 / 0")
            self.deck_progress_bar.set_fraction(0.0)
            self.prev_btn.set_sensitive(False)
            self.next_btn.set_sensitive(False)
            self.reveal_btn.set_sensitive(False)
            return

        self.content_stack.set_visible_child_name("card")
        card = self.deck[self.current_index]
        prog = self.progress_map.get(card.id, CardProgress(card_id=card.id))

        self.answered_this_view = False
        self.selected_this_view = None

        self.display_options, self.display_correct_index = present_options(
            card, shuffle_options=self.shuffle_options, rng=self.rng
        )

        # Update card metadata
        self.domain_badge.set_label(card.domain)
        self.objective_badge.set_label(card.objective)
        self.card_id_label.set_label(f"Card #{card.id}")

        for cls in ("status-new", "status-mastered", "status-review"):
            self.status_badge.remove_css_class(cls)
        if prog.mastered:
            self.status_badge.set_label("Mastered")
            self.status_badge.add_css_class("status-mastered")
        elif prog.needs_review:
            self.status_badge.set_label("Needs Review")
            self.status_badge.add_css_class("status-review")
        else:
            self.status_badge.set_label("New")
            self.status_badge.add_css_class("status-new")

        # Update flag button without firing handler
        self.flag_btn.handler_block(self._flag_handler_id)
        self.flag_btn.set_active(prog.flagged)
        self.flag_btn.set_label("★ Flagged" if prog.flagged else "☆ Flag")
        if prog.flagged:
            self.flag_btn.add_css_class("flag-active")
        else:
            self.flag_btn.remove_css_class("flag-active")
        self.flag_btn.handler_unblock(self._flag_handler_id)

        self.question_label.set_label(card.question)

        # Reset option buttons
        for idx in range(4):
            btn = self.option_buttons[idx]
            btn.set_sensitive(True)
            for cls in ("option-correct", "option-wrong", "option-dimmed"):
                btn.remove_css_class(cls)
            self.option_labels[idx].set_label(self.display_options[idx])
            self.option_status_labels[idx].set_label("")

        # Hide explanation panel
        self.explanation_revealer.set_reveal_child(False)
        for cls in ("explanation-correct", "explanation-wrong"):
            self.explanation_box.remove_css_class(cls)

        # Progress and navigation controls
        total_deck = len(self.deck)
        pos = self.current_index + 1
        self.deck_counter_label.set_label(f"Card {pos} / {total_deck}")
        self.deck_progress_bar.set_fraction(pos / total_deck)
        self.prev_btn.set_sensitive(self.current_index > 0)
        self.reveal_btn.set_sensitive(True)
        self.next_btn.set_sensitive(True)
        self.next_btn.set_label(
            "Finish Set →" if self.current_index == total_deck - 1 else "Next Card →"
        )

    def _on_option_clicked(self, _button: Gtk.Button, idx: int) -> None:
        if self.answered_this_view or not self.deck:
            return
        self._submit_answer(idx)

    def _submit_answer(self, chosen_idx: int) -> None:
        card = self.deck[self.current_index]
        is_correct = chosen_idx == self.display_correct_index
        self.answered_this_view = True
        self.selected_this_view = chosen_idx

        updated_prog = self.store.record_answer(card.id, is_correct)
        self.progress_map[card.id] = updated_prog
        self.session_answered += 1
        if is_correct:
            self.session_correct += 1

        self._style_answered_options(chosen_idx=chosen_idx)
        self._show_explanation(card, is_correct=is_correct, revealed_only=False)

        for cls in ("status-new", "status-mastered", "status-review"):
            self.status_badge.remove_css_class(cls)
        if is_correct:
            self.status_badge.set_label("Mastered")
            self.status_badge.add_css_class("status-mastered")
        else:
            self.status_badge.set_label("Needs Review")
            self.status_badge.add_css_class("status-review")

        self.reveal_btn.set_sensitive(False)
        self._update_header_stats()

    def _on_reveal_clicked(self, _button: Gtk.Button | None) -> None:
        if not self.deck or self.answered_this_view:
            return
        card = self.deck[self.current_index]
        self.answered_this_view = True
        self._style_answered_options(chosen_idx=None)
        self._show_explanation(card, is_correct=True, revealed_only=True)
        self.reveal_btn.set_sensitive(False)

    def _style_answered_options(self, chosen_idx: int | None) -> None:
        for idx, btn in enumerate(self.option_buttons):
            btn.set_sensitive(False)
            if idx == self.display_correct_index:
                btn.add_css_class("option-correct")
                self.option_status_labels[idx].set_label("✓")
            elif chosen_idx is not None and idx == chosen_idx:
                btn.add_css_class("option-wrong")
                self.option_status_labels[idx].set_label("✗")
            else:
                btn.add_css_class("option-dimmed")

    def _show_explanation(
        self, card: Flashcard, is_correct: bool, revealed_only: bool
    ) -> None:
        for cls in ("explanation-correct", "explanation-wrong"):
            self.explanation_box.remove_css_class(cls)

        correct_letter = OPTION_LETTERS[self.display_correct_index]
        if revealed_only:
            self.explanation_heading.set_label(f"Answer: Option {correct_letter}")
        elif is_correct:
            self.explanation_heading.set_label(f"Correct! (Option {correct_letter})")
            self.explanation_box.add_css_class("explanation-correct")
        else:
            self.explanation_heading.set_label(
                f"Incorrect — Correct answer is Option {correct_letter}"
            )
            self.explanation_box.add_css_class("explanation-wrong")

        self.explanation_body.set_label(card.explanation)
        self.explanation_revealer.set_reveal_child(True)

    def _navigate(self, delta: int) -> None:
        if not self.deck:
            return
        new_idx = max(0, min(len(self.deck) - 1, self.current_index + delta))
        if new_idx != self.current_index:
            self.current_index = new_idx
            self._render_current_card()

    def _on_next_clicked(self, _button: Gtk.Button | None) -> None:
        if not self.deck:
            return
        if self.current_index < len(self.deck) - 1:
            self._navigate(1)
            return

        # Reached end of deck/session
        if self.study_mode in ("quick25", "exam50"):
            self._show_session_summary()
        else:
            self.current_index = 0
            self._render_current_card()
            self.toast_overlay.add_toast(Adw.Toast.new("Looped back to the start of this deck."))

    def _show_session_summary(self) -> None:
        pct = (
            (self.session_correct / self.session_answered * 100.0)
            if self.session_answered > 0
            else 0.0
        )
        dialog = Adw.AlertDialog(
            heading="Practice Set Complete",
            body=(
                f"You answered {self.session_correct} of {self.session_answered} "
                f"questions correctly ({pct:.1f}%)."
            ),
        )
        dialog.add_response("close", "Stay Here")
        dialog.add_response("review", "Review Missed")
        dialog.add_response("newset", "New Random Set")
        dialog.set_default_response("newset")
        dialog.set_response_appearance("newset", Adw.ResponseAppearance.SUGGESTED)

        def on_response(_dlg: Adw.AlertDialog, response: str) -> None:
            if response == "newset":
                self._rebuild_deck(reset_index=True)
            elif response == "review":
                review_idx = [k for k, _ in STUDY_MODES].index("review")
                self.mode_dropdown.set_selected(review_idx)

        dialog.connect("response", on_response)
        dialog.present(self)

    def _update_header_stats(self) -> None:
        stats = summarize_stats(self.all_cards, self.progress_map)
        answered = stats["answered"]
        total = stats["total"]
        mastered = stats["mastered"]
        accuracy = stats["accuracy"]
        streak = self.store.get_streak()
        self.window_title.set_subtitle(
            f"{answered}/{total} studied · {mastered} mastered · {accuracy:.0f}% acc · Streak {streak}"
        )

    def _on_domain_changed(self, dropdown: Gtk.DropDown, _pspec: object) -> None:
        sel = dropdown.get_selected()
        self.domain_filter = "ALL" if sel == 0 else DOMAINS[sel - 1]
        self._rebuild_deck(reset_index=True)

    def _on_mode_changed(self, dropdown: Gtk.DropDown, _pspec: object) -> None:
        sel = dropdown.get_selected()
        self.study_mode = STUDY_MODES[sel][0]
        self._rebuild_deck(reset_index=True)

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self.search_query = entry.get_text()
        self._rebuild_deck(reset_index=True)

    def _on_shuffle_deck_toggled(self, btn: Gtk.ToggleButton) -> None:
        self.shuffle_deck = btn.get_active()
        self._rebuild_deck(reset_index=True)

    def _on_shuffle_opts_toggled(self, btn: Gtk.ToggleButton) -> None:
        self.shuffle_options = btn.get_active()
        if self.deck and not self.answered_this_view:
            self._render_current_card()

    def _on_flag_toggled(self, btn: Gtk.ToggleButton) -> None:
        if not self.deck:
            return
        card = self.deck[self.current_index]
        flagged = btn.get_active()
        prog = self.store.set_flagged(card.id, flagged)
        self.progress_map[card.id] = prog
        btn.set_label("★ Flagged" if flagged else "☆ Flag")
        if flagged:
            btn.add_css_class("flag-active")
        else:
            btn.remove_css_class("flag-active")

    def _on_clear_filters(self, _button: Gtk.Button) -> None:
        self.domain_dropdown.set_selected(0)
        self.mode_dropdown.set_selected(0)
        self.search_entry.set_text("")

    def _jump_random_card(self) -> None:
        if not self.deck:
            return
        self.current_index = self.rng.randrange(len(self.deck))
        self._render_current_card()

    def _on_cycle_theme(self, _button: Gtk.Button) -> None:
        style_mgr = Adw.StyleManager.get_default()
        self._theme_mode = (self._theme_mode + 1) % 3
        if self._theme_mode == 0:
            style_mgr.set_color_scheme(Adw.ColorScheme.DEFAULT)
            self.theme_btn.set_label("Theme: Auto")
        elif self._theme_mode == 1:
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
            self.theme_btn.set_label("Theme: Dark")
        else:
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
            self.theme_btn.set_label("Theme: Light")

    def _on_open_stats_dialog(self, _button: Gtk.Button | None) -> None:
        self.progress_map = self.store.get_all_progress()
        stats = summarize_stats(self.all_cards, self.progress_map)
        domain_stats: dict[str, dict[str, int]] = stats["domains"]  # type: ignore[assignment]

        dialog = Adw.Dialog()
        dialog.set_title("CCST Domain Progress")
        dialog.set_content_width(640)
        dialog.set_content_height(600)

        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        tv.add_top_bar(hb)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        body.set_margin_top(16)
        body.set_margin_bottom(20)
        body.set_margin_start(18)
        body.set_margin_end(18)

        summary_lbl = Gtk.Label(
            label=(
                f"Answered: {stats['answered']} / {stats['total']}   ·   "
                f"Mastered: {stats['mastered']}   ·   "
                f"Needs Review: {stats['review']}   ·   "
                f"Flagged: {stats['flagged']}\n"
                f"Overall Accuracy: {stats['accuracy']:.1f}%   ·   "
                f"Current Streak: {self.store.get_streak()}   ·   "
                f"Best Streak: {self.store.get_best_streak()}"
            )
        )
        summary_lbl.set_wrap(True)
        summary_lbl.set_xalign(0.0)
        summary_lbl.add_css_class("domain-stat-row")
        body.append(summary_lbl)

        for idx, dom in enumerate(DOMAINS, start=1):
            ds = domain_stats[dom]
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            row.add_css_class("domain-stat-row")

            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            name_lbl = Gtk.Label(label=dom)
            name_lbl.set_xalign(0.0)
            name_lbl.set_hexpand(True)
            name_lbl.add_css_class("heading")
            top.append(name_lbl)

            study_btn = Gtk.Button(label="Study")
            study_btn.connect("clicked", self._on_study_domain_from_dialog, idx, dialog)
            top.append(study_btn)
            row.append(top)

            bar = Gtk.ProgressBar()
            bar.set_fraction(ds["mastered"] / ds["total"] if ds["total"] else 0.0)
            row.append(bar)

            detail = Gtk.Label(
                label=(
                    f"{ds['mastered']} / {ds['total']} mastered  ·  "
                    f"{ds['answered']} attempted  ·  "
                    f"{ds['review']} missed  ·  "
                    f"{ds['flagged']} flagged"
                )
            )
            detail.set_xalign(0.0)
            detail.add_css_class("dim-label")
            row.append(detail)

            body.append(row)

        scrolled.set_child(body)
        tv.set_content(scrolled)
        dialog.set_child(tv)
        dialog.present(self)

    def _on_study_domain_from_dialog(
        self, _btn: Gtk.Button, dropdown_index: int, dialog: Adw.Dialog
    ) -> None:
        self.domain_dropdown.set_selected(dropdown_index)
        self.mode_dropdown.set_selected(0)
        dialog.close()

    def _confirm_reset_progress(self) -> None:
        dialog = Adw.AlertDialog(
            heading="Reset Study Progress?",
            body="This will clear all recorded attempts, mastery status, flags, and streaks. Your 300 flashcards will remain intact.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("reset", "Reset Progress")
        dialog.set_response_appearance("reset", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")

        def on_resp(_dlg: Adw.AlertDialog, resp: str) -> None:
            if resp == "reset":
                self.store.reset_progress()
                self.session_answered = 0
                self.session_correct = 0
                self._rebuild_deck(reset_index=True)
                self.toast_overlay.add_toast(Adw.Toast.new("Study progress reset."))

        dialog.connect("response", on_resp)
        dialog.present(self)

    def _show_about_dialog(self) -> None:
        about = Adw.AboutDialog(
            application_name="Cisco CCST Networking Flashcards",
            application_icon="ccst-flashcards",
            version=__version__,
            comments=(
                "300 four-option multiple-choice flashcards aligned to the official "
                "Cisco Certified Support Technician (CCST) Networking 100-150 blueprint."
            ),
        )
        about.present(self)


class CcstFlashcardsApp(Adw.Application):
    """GTK4 / Libadwaita application wrapper."""

    def __init__(
        self,
        cards_path: Path | None = None,
        db_path: Path | None = None,
        flags: Gio.ApplicationFlags = Gio.ApplicationFlags.DEFAULT_FLAGS,
    ) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=flags,
        )
        self.cards_path = cards_path
        self.db_path = db_path
        self.store: ProgressStore | None = None
        self.window: FlashcardWindow | None = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        css_provider = Gtk.CssProvider()
        css_file = Path(__file__).resolve().parent / "style.css"
        css_provider.load_from_path(str(css_file))
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Primary>q"])

    def do_activate(self) -> None:
        if self.window is None:
            cards = load_cards(self.cards_path)
            self.store = ProgressStore(self.db_path)
            self.window = FlashcardWindow(self, cards, self.store)
        self.window.present()

    def do_shutdown(self) -> None:
        if self.store is not None:
            self.store.close()
            self.store = None
        Adw.Application.do_shutdown(self)


def run_gui(argv: list[str] | None = None) -> int:
    """Launch the GTK4/Libadwaita flashcard desktop application."""
    app = CcstFlashcardsApp()
    return app.run(argv)
