"""Cross-platform Tkinter desktop GUI (Windows primary, macOS/Linux compatible)."""

from __future__ import annotations

import random
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from .model import (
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

OPTION_LETTERS = ("A", "B", "C", "D")

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#14181f",
        "surface": "#1c222d",
        "surface_alt": "#242c3a",
        "surface_hover": "#2a3548",
        "border": "#313b4d",
        "fg": "#eef2f7",
        "fg_muted": "#9aa7ba",
        "accent": "#049fd9",
        "accent_bg": "#15364a",
        "accent_fg": "#5ad2ff",
        "correct_bg": "#163829",
        "correct_border": "#26a269",
        "correct_fg": "#57e389",
        "wrong_bg": "#3b1b20",
        "wrong_border": "#e01b24",
        "wrong_fg": "#ff7b7b",
        "warn_bg": "#3c3012",
        "warn_fg": "#f6c945",
        "keycap_bg": "#2b3546",
    },
    "light": {
        "bg": "#f3f6fa",
        "surface": "#ffffff",
        "surface_alt": "#eef2f6",
        "surface_hover": "#e4eef7",
        "border": "#d0d9e4",
        "fg": "#18202b",
        "fg_muted": "#5b6778",
        "accent": "#007db8",
        "accent_bg": "#dff2fb",
        "accent_fg": "#006494",
        "correct_bg": "#e4f6ec",
        "correct_border": "#26a269",
        "correct_fg": "#197a4b",
        "wrong_bg": "#fdeaea",
        "wrong_border": "#e01b24",
        "wrong_fg": "#b8141c",
        "warn_bg": "#fef5da",
        "warn_fg": "#946200",
        "keycap_bg": "#dde5ef",
    },
}


def _enable_windows_dpi_awareness() -> None:
    """Enable sharp per-monitor/system DPI rendering on Windows."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class FlashcardTkApp(tk.Tk):
    """Native Tkinter desktop window for studying the 300 CCST Networking cards."""

    def __init__(
        self,
        cards_path: Path | None = None,
        db_path: Path | None = None,
    ) -> None:
        _enable_windows_dpi_awareness()
        super().__init__()

        self.all_cards = load_cards(cards_path)
        self.store = ProgressStore(db_path)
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

        self.theme_name = "dark"
        self._wrap_width = 720
        self._option_states: list[str] = ["normal"] * 4
        self._hover_idx: int | None = None

        self.title("Cisco CCST Networking Flashcards (100-150)")
        self.geometry("960x780")
        self.minsize(680, 580)

        self.font_family = "Segoe UI" if sys.platform == "win32" else "TkDefaultFont"
        self.style = ttk.Style(self)
        if "clam" in self.style.theme_names():
            self.style.theme_use("clam")

        self._build_ui()
        self._apply_theme()
        self._bind_shortcuts()
        self._rebuild_deck(reset_index=True)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        self.root_frame = tk.Frame(self)
        self.root_frame.pack(fill="both", expand=True)

        # Header bar
        self.header_frame = tk.Frame(self.root_frame, padx=18, pady=12)
        self.header_frame.pack(fill="x")

        title_col = tk.Frame(self.header_frame)
        title_col.pack(side="left", fill="x", expand=True)
        self.title_col = title_col

        self.header_title = tk.Label(
            title_col,
            text="Cisco CCST Networking (100-150)",
            font=(self.font_family, 14, "bold"),
            anchor="w",
        )
        self.header_title.pack(anchor="w")

        self.header_subtitle = tk.Label(
            title_col,
            text="300 Flashcards",
            font=(self.font_family, 9),
            anchor="w",
        )
        self.header_subtitle.pack(anchor="w")

        btn_bar = tk.Frame(self.header_frame)
        btn_bar.pack(side="right")
        self.header_btn_bar = btn_bar

        self.stats_btn = tk.Button(
            btn_bar,
            text="Domains & Stats",
            command=self._open_stats_dialog,
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.stats_btn.pack(side="left", padx=4)

        self.shuffle_deck_btn = tk.Button(
            btn_bar,
            text="Shuffle Deck: Off",
            command=self._toggle_shuffle_deck,
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.shuffle_deck_btn.pack(side="left", padx=4)

        self.shuffle_opts_btn = tk.Button(
            btn_bar,
            text="Mix A-D: On",
            command=self._toggle_shuffle_options,
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.shuffle_opts_btn.pack(side="left", padx=4)

        self.theme_btn = tk.Button(
            btn_bar,
            text="Theme: Dark",
            command=self._toggle_theme,
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.theme_btn.pack(side="left", padx=4)

        self.reset_btn = tk.Button(
            btn_bar,
            text="Reset",
            command=self._confirm_reset,
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.reset_btn.pack(side="left", padx=4)

        # Filter & progress row
        self.filter_frame = tk.Frame(self.root_frame, padx=18, pady=6)
        self.filter_frame.pack(fill="x")

        controls = tk.Frame(self.filter_frame)
        controls.pack(fill="x")
        self.controls_frame = controls

        domain_counts = {d: 0 for d in DOMAINS}
        for c in self.all_cards:
            domain_counts[c.domain] += 1
        self._domain_values = ["All Domains (300)"] + [
            f"{d} ({domain_counts[d]})" for d in DOMAINS
        ]
        self.domain_var = tk.StringVar(value=self._domain_values[0])
        self.domain_combo = ttk.Combobox(
            controls,
            textvariable=self.domain_var,
            values=self._domain_values,
            state="readonly",
            width=34,
        )
        self.domain_combo.pack(side="left", padx=(0, 8))
        self.domain_combo.bind("<<ComboboxSelected>>", self._on_domain_changed)

        self._mode_labels = [label for _, label in STUDY_MODES]
        self.mode_var = tk.StringVar(value=self._mode_labels[0])
        self.mode_combo = ttk.Combobox(
            controls,
            textvariable=self.mode_var,
            values=self._mode_labels,
            state="readonly",
            width=24,
        )
        self.mode_combo.pack(side="left", padx=(0, 8))
        self.mode_combo.bind("<<ComboboxSelected>>", self._on_mode_changed)

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._on_search_changed())
        self.search_entry = tk.Entry(
            controls,
            textvariable=self.search_var,
            font=(self.font_family, 10),
            relief="flat",
        )
        self.search_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 6))

        self.clear_search_btn = tk.Button(
            controls,
            text="Clear",
            command=self._clear_search,
            relief="flat",
            padx=8,
            pady=3,
            cursor="hand2",
        )
        self.clear_search_btn.pack(side="left")

        prog_row = tk.Frame(self.filter_frame)
        prog_row.pack(fill="x", pady=(8, 2))
        self.prog_row = prog_row

        self.progress_bar = ttk.Progressbar(prog_row, mode="determinate", maximum=100.0)
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=(0, 12))

        self.counter_lbl = tk.Label(
            prog_row, text="Card 1 / 300", font=(self.font_family, 9, "bold")
        )
        self.counter_lbl.pack(side="right")

        # Main study stage with canvas scroll support
        self.stage_container = tk.Frame(self.root_frame, padx=18, pady=6)
        self.stage_container.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(self.stage_container, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(
            self.stage_container, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.stage_inner = tk.Frame(self.canvas)
        self.canvas_window = self.canvas.create_window(
            (0, 0), window=self.stage_inner, anchor="nw"
        )
        self.stage_inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # Card surface
        self.card_surface = tk.Frame(self.stage_inner, padx=22, pady=18, bd=1, relief="solid")
        self.card_surface.pack(fill="x", expand=True, pady=4)

        meta_row = tk.Frame(self.card_surface)
        meta_row.pack(fill="x", pady=(0, 10))
        self.meta_row = meta_row

        self.domain_badge = tk.Label(
            meta_row, text="", font=(self.font_family, 9, "bold"), padx=10, pady=3
        )
        self.domain_badge.pack(side="left", padx=(0, 6))

        self.objective_badge = tk.Label(
            meta_row, text="", font=(self.font_family, 9), padx=10, pady=3
        )
        self.objective_badge.pack(side="left", padx=(0, 6))

        self.status_badge = tk.Label(
            meta_row, text="New", font=(self.font_family, 9, "bold"), padx=10, pady=3
        )
        self.status_badge.pack(side="left")

        self.flag_btn = tk.Button(
            meta_row,
            text="☆ Flag",
            command=self._toggle_flag,
            relief="flat",
            padx=10,
            pady=3,
            cursor="hand2",
        )
        self.flag_btn.pack(side="right")

        self.card_id_lbl = tk.Label(
            meta_row, text="Card #1", font=(self.font_family, 9), padx=8
        )
        self.card_id_lbl.pack(side="right")

        self.question_lbl = tk.Label(
            self.card_surface,
            text="",
            font=(self.font_family, 13, "bold"),
            justify="left",
            anchor="w",
            wraplength=self._wrap_width,
        )
        self.question_lbl.pack(fill="x", pady=(4, 14))

        # 4 Option rows
        self.options_container = tk.Frame(self.card_surface)
        self.options_container.pack(fill="x")

        self.option_frames: list[tk.Frame] = []
        self.option_keycaps: list[tk.Label] = []
        self.option_texts: list[tk.Label] = []
        self.option_marks: list[tk.Label] = []

        for idx in range(4):
            frame = tk.Frame(
                self.options_container, padx=12, pady=10, bd=1, relief="solid", cursor="hand2"
            )
            frame.pack(fill="x", pady=5)

            keycap = tk.Label(
                frame,
                text=OPTION_LETTERS[idx],
                font=(self.font_family, 10, "bold"),
                width=3,
                pady=3,
            )
            keycap.pack(side="left", padx=(0, 12))

            text_lbl = tk.Label(
                frame,
                text="",
                font=(self.font_family, 11),
                justify="left",
                anchor="w",
                wraplength=self._wrap_width - 90,
            )
            text_lbl.pack(side="left", fill="x", expand=True)

            mark_lbl = tk.Label(frame, text="", font=(self.font_family, 12, "bold"), width=3)
            mark_lbl.pack(side="right", padx=(8, 0))

            for widget in (frame, keycap, text_lbl, mark_lbl):
                widget.bind("<Button-1>", lambda _e, i=idx: self._on_option_clicked(i))
                widget.bind("<Enter>", lambda _e, i=idx: self._on_option_hover(i, True))
                widget.bind("<Leave>", lambda _e, i=idx: self._on_option_hover(i, False))

            self.option_frames.append(frame)
            self.option_keycaps.append(keycap)
            self.option_texts.append(text_lbl)
            self.option_marks.append(mark_lbl)

        # Explanation box
        self.explanation_frame = tk.Frame(self.card_surface, padx=14, pady=12, bd=1, relief="solid")
        self.explanation_heading = tk.Label(
            self.explanation_frame,
            text="",
            font=(self.font_family, 10, "bold"),
            justify="left",
            anchor="w",
            wraplength=self._wrap_width - 40,
        )
        self.explanation_heading.pack(fill="x", pady=(0, 4))

        self.explanation_body = tk.Label(
            self.explanation_frame,
            text="",
            font=(self.font_family, 10),
            justify="left",
            anchor="w",
            wraplength=self._wrap_width - 40,
        )
        self.explanation_body.pack(fill="x")

        # Empty state frame (shown inside stage_inner when 0 cards match)
        self.empty_frame = tk.Frame(self.stage_inner, padx=32, pady=48, bd=1, relief="solid")
        self.empty_title = tk.Label(
            self.empty_frame,
            text="No Matching Flashcards",
            font=(self.font_family, 14, "bold"),
        )
        self.empty_title.pack(pady=(0, 6))
        self.empty_desc = tk.Label(
            self.empty_frame,
            text="Adjust your domain, study mode, or search filter to continue studying.",
            font=(self.font_family, 10),
        )
        self.empty_desc.pack(pady=(0, 14))
        self.empty_reset_btn = tk.Button(
            self.empty_frame,
            text="Show All 300 Cards",
            command=self._clear_all_filters,
            relief="flat",
            padx=16,
            pady=8,
            cursor="hand2",
        )
        self.empty_reset_btn.pack()

        # Bottom navigation bar
        self.nav_frame = tk.Frame(self.root_frame, padx=18, pady=12)
        self.nav_frame.pack(fill="x")

        nav_btns = tk.Frame(self.nav_frame)
        nav_btns.pack(fill="x")
        self.nav_btns_frame = nav_btns

        self.prev_btn = tk.Button(
            nav_btns,
            text="← Previous",
            command=lambda: self._navigate(-1),
            relief="flat",
            padx=14,
            pady=7,
            cursor="hand2",
        )
        self.prev_btn.pack(side="left")

        self.next_btn = tk.Button(
            nav_btns,
            text="Next Card →",
            command=self._on_next_clicked,
            relief="flat",
            padx=16,
            pady=7,
            cursor="hand2",
            font=(self.font_family, 10, "bold"),
        )
        self.next_btn.pack(side="right")

        self.reveal_btn = tk.Button(
            nav_btns,
            text="Reveal Answer",
            command=self._on_reveal_clicked,
            relief="flat",
            padx=14,
            pady=7,
            cursor="hand2",
        )
        self.reveal_btn.pack(side="right", padx=(0, 8))

        self.hint_lbl = tk.Label(
            self.nav_frame,
            text="Shortcuts: 1–4 or A–D answer · Space reveal/next · ←/→ navigate · F flag · S shuffle · Ctrl+F search",
            font=(self.font_family, 8),
        )
        self.hint_lbl.pack(pady=(6, 0))

    def _on_inner_configure(self, _event: tk.Event[tk.Misc]) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event: tk.Event[tk.Misc]) -> None:
        width = max(480, event.width - 4)
        self.canvas.itemconfigure(self.canvas_window, width=width)
        wrap = max(380, width - 64)
        if abs(wrap - self._wrap_width) >= 12:
            self._wrap_width = wrap
            self.question_lbl.configure(wraplength=wrap)
            self.explanation_heading.configure(wraplength=wrap - 24)
            self.explanation_body.configure(wraplength=wrap - 24)
            for lbl in self.option_texts:
                lbl.configure(wraplength=max(260, wrap - 105))

    def _on_mousewheel(self, event: tk.Event[tk.Misc]) -> None:
        if self.canvas.winfo_exists():
            delta = int(-1 * (event.delta / 120)) if event.delta else 0
            if delta:
                self.canvas.yview_scroll(delta, "units")

    def _bind_shortcuts(self) -> None:
        self.bind("<KeyPress>", self._on_key_press)
        self.bind("<Control-f>", lambda _e: self._focus_search())
        self.bind("<Control-F>", lambda _e: self._focus_search())
        self.bind("<Control-d>", lambda _e: self._open_stats_dialog())
        self.bind("<Control-D>", lambda _e: self._open_stats_dialog())
        self.bind("<Control-q>", lambda _e: self._on_close())
        self.bind("<Control-Q>", lambda _e: self._on_close())

    def _focus_search(self) -> None:
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, tk.END)

    def _on_key_press(self, event: tk.Event[tk.Misc]) -> None:
        focused = self.focus_get()
        if focused is self.search_entry:
            if event.keysym == "Escape":
                self.card_surface.focus_set()
            return

        sym = event.keysym
        key_map = {
            "1": 0,
            "KP_1": 0,
            "a": 0,
            "A": 0,
            "2": 1,
            "KP_2": 1,
            "b": 1,
            "B": 1,
            "3": 2,
            "KP_3": 2,
            "c": 2,
            "C": 2,
            "4": 3,
            "KP_4": 3,
            "d": 3,
            "D": 3,
        }
        if sym in key_map and self.deck and not self.answered_this_view:
            self._submit_answer(key_map[sym])
            return

        if sym in ("Right", "n", "N"):
            self._on_next_clicked()
        elif sym in ("Left", "p", "P"):
            self._navigate(-1)
        elif sym in ("r", "R"):
            self._on_reveal_clicked()
        elif sym in ("space", "Return", "KP_Enter"):
            if not self.answered_this_view:
                self._on_reveal_clicked()
            else:
                self._on_next_clicked()
        elif sym in ("f", "F"):
            self._toggle_flag()
        elif sym in ("s", "S"):
            self._toggle_shuffle_deck()

    def _apply_theme(self) -> None:
        t = THEMES[self.theme_name]
        self.configure(bg=t["bg"])
        for f in (
            self.root_frame,
            self.header_frame,
            self.title_col,
            self.header_btn_bar,
            self.filter_frame,
            self.controls_frame,
            self.prog_row,
            self.stage_container,
            self.stage_inner,
            self.nav_frame,
            self.nav_btns_frame,
        ):
            f.configure(bg=t["bg"])

        self.canvas.configure(bg=t["bg"])
        self.header_title.configure(bg=t["bg"], fg=t["fg"])
        self.header_subtitle.configure(bg=t["bg"], fg=t["fg_muted"])
        self.counter_lbl.configure(bg=t["bg"], fg=t["fg"])
        self.hint_lbl.configure(bg=t["bg"], fg=t["fg_muted"])

        for btn in (
            self.stats_btn,
            self.shuffle_deck_btn,
            self.shuffle_opts_btn,
            self.theme_btn,
            self.reset_btn,
            self.clear_search_btn,
            self.prev_btn,
            self.reveal_btn,
        ):
            btn.configure(
                bg=t["surface_alt"],
                fg=t["fg"],
                activebackground=t["surface_hover"],
                activeforeground=t["fg"],
            )

        self.next_btn.configure(
            bg=t["accent"],
            fg="#ffffff",
            activebackground=t["accent"],
            activeforeground="#ffffff",
        )
        self.empty_reset_btn.configure(
            bg=t["accent"],
            fg="#ffffff",
            activebackground=t["accent"],
            activeforeground="#ffffff",
        )

        self.search_entry.configure(
            bg=t["surface"],
            fg=t["fg"],
            insertbackground=t["fg"],
            highlightthickness=1,
            highlightbackground=t["border"],
            highlightcolor=t["accent"],
        )

        self.card_surface.configure(
            bg=t["surface"], highlightbackground=t["border"], highlightcolor=t["border"]
        )
        self.meta_row.configure(bg=t["surface"])
        self.options_container.configure(bg=t["surface"])
        self.domain_badge.configure(bg=t["accent_bg"], fg=t["accent_fg"])
        self.objective_badge.configure(bg=t["surface_alt"], fg=t["fg"])
        self.card_id_lbl.configure(bg=t["surface"], fg=t["fg_muted"])
        self.question_lbl.configure(bg=t["surface"], fg=t["fg"])

        self.empty_frame.configure(bg=t["surface"])
        self.empty_title.configure(bg=t["surface"], fg=t["fg"])
        self.empty_desc.configure(bg=t["surface"], fg=t["fg_muted"])

        self.style.configure(
            "TCombobox",
            fieldbackground=t["surface"],
            background=t["surface_alt"],
            foreground=t["fg"],
        )
        self.style.configure(
            "TProgressbar",
            troughcolor=t["surface_alt"],
            background=t["accent"],
        )

        self._refresh_option_styles()
        self._refresh_card_badges()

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
            self.card_surface.pack_forget()
            self.empty_frame.pack(fill="x", expand=True, pady=12)
            self.counter_lbl.configure(text="0 / 0")
            self.progress_bar.configure(value=0.0)
            self.prev_btn.configure(state="disabled")
            self.next_btn.configure(state="disabled")
            self.reveal_btn.configure(state="disabled")
            return

        self.empty_frame.pack_forget()
        if not self.card_surface.winfo_ismapped():
            self.card_surface.pack(fill="x", expand=True, pady=4)

        card = self.deck[self.current_index]
        self.answered_this_view = False
        self.selected_this_view = None
        self._option_states = ["normal"] * 4
        self._hover_idx = None

        self.display_options, self.display_correct_index = present_options(
            card, shuffle_options=self.shuffle_options, rng=self.rng
        )

        self.domain_badge.configure(text=card.domain)
        self.objective_badge.configure(text=card.objective)
        self.card_id_lbl.configure(text=f"Card #{card.id}")
        self.question_lbl.configure(text=card.question)

        for idx in range(4):
            self.option_texts[idx].configure(text=self.display_options[idx])
            self.option_marks[idx].configure(text="")

        self.explanation_frame.pack_forget()
        self._refresh_card_badges()
        self._refresh_option_styles()

        total = len(self.deck)
        pos = self.current_index + 1
        self.counter_lbl.configure(text=f"Card {pos} / {total}")
        self.progress_bar.configure(value=(pos / total) * 100.0)
        self.prev_btn.configure(state="normal" if self.current_index > 0 else "disabled")
        self.reveal_btn.configure(state="normal")
        self.next_btn.configure(state="normal")
        self.next_btn.configure(
            text="Finish Set →" if self.current_index == total - 1 else "Next Card →"
        )
        self.canvas.yview_moveto(0.0)

    def _refresh_card_badges(self) -> None:
        if not self.deck:
            return
        t = THEMES[self.theme_name]
        card = self.deck[self.current_index]
        prog = self.progress_map.get(card.id, CardProgress(card_id=card.id))

        if prog.mastered:
            self.status_badge.configure(
                text="Mastered", bg=t["correct_bg"], fg=t["correct_fg"]
            )
        elif prog.needs_review:
            self.status_badge.configure(
                text="Needs Review", bg=t["warn_bg"], fg=t["warn_fg"]
            )
        else:
            self.status_badge.configure(
                text="New", bg=t["surface_alt"], fg=t["fg_muted"]
            )

        if prog.flagged:
            self.flag_btn.configure(
                text="★ Flagged", bg=t["warn_bg"], fg=t["warn_fg"]
            )
        else:
            self.flag_btn.configure(
                text="☆ Flag", bg=t["surface_alt"], fg=t["fg"]
            )

    def _refresh_option_styles(self) -> None:
        t = THEMES[self.theme_name]
        for idx in range(4):
            state = self._option_states[idx]
            frame = self.option_frames[idx]
            keycap = self.option_keycaps[idx]
            text_lbl = self.option_texts[idx]
            mark_lbl = self.option_marks[idx]

            if state == "correct":
                bg, fg, kbg, kfg = t["correct_bg"], t["fg"], t["correct_border"], "#ffffff"
                mark_fg = t["correct_fg"]
            elif state == "wrong":
                bg, fg, kbg, kfg = t["wrong_bg"], t["fg"], t["wrong_border"], "#ffffff"
                mark_fg = t["wrong_fg"]
            elif state == "dimmed":
                bg, fg, kbg, kfg = t["surface_alt"], t["fg_muted"], t["keycap_bg"], t["fg_muted"]
                mark_fg = t["fg_muted"]
            elif self._hover_idx == idx and not self.answered_this_view:
                bg, fg, kbg, kfg = t["surface_hover"], t["fg"], t["accent"], "#ffffff"
                mark_fg = t["fg"]
            else:
                bg, fg, kbg, kfg = t["surface_alt"], t["fg"], t["keycap_bg"], t["fg"]
                mark_fg = t["fg"]

            frame.configure(bg=bg)
            keycap.configure(bg=kbg, fg=kfg)
            text_lbl.configure(bg=bg, fg=fg)
            mark_lbl.configure(bg=bg, fg=mark_fg)

    def _on_option_hover(self, idx: int, entering: bool) -> None:
        if self.answered_this_view:
            return
        self._hover_idx = idx if entering else None
        self._refresh_option_styles()

    def _on_option_clicked(self, idx: int) -> None:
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

        self._style_answered(chosen_idx=chosen_idx)
        self._show_explanation(card, is_correct=is_correct, revealed_only=False)
        self._refresh_card_badges()
        self.reveal_btn.configure(state="disabled")
        self._update_header_stats()

    def _on_reveal_clicked(self) -> None:
        if not self.deck or self.answered_this_view:
            return
        card = self.deck[self.current_index]
        self.answered_this_view = True
        self._style_answered(chosen_idx=None)
        self._show_explanation(card, is_correct=True, revealed_only=True)
        self.reveal_btn.configure(state="disabled")

    def _style_answered(self, chosen_idx: int | None) -> None:
        for idx in range(4):
            if idx == self.display_correct_index:
                self._option_states[idx] = "correct"
                self.option_marks[idx].configure(text="✓")
            elif chosen_idx is not None and idx == chosen_idx:
                self._option_states[idx] = "wrong"
                self.option_marks[idx].configure(text="✗")
            else:
                self._option_states[idx] = "dimmed"
                self.option_marks[idx].configure(text="")
        self._refresh_option_styles()

    def _show_explanation(
        self, card: Flashcard, is_correct: bool, revealed_only: bool
    ) -> None:
        t = THEMES[self.theme_name]
        correct_letter = OPTION_LETTERS[self.display_correct_index]
        if revealed_only:
            heading = f"Answer: Option {correct_letter}"
            bg, hfg = t["accent_bg"], t["accent_fg"]
        elif is_correct:
            heading = f"Correct! (Option {correct_letter})"
            bg, hfg = t["correct_bg"], t["correct_fg"]
        else:
            heading = f"Incorrect — Correct answer is Option {correct_letter}"
            bg, hfg = t["wrong_bg"], t["wrong_fg"]

        self.explanation_frame.configure(bg=bg)
        self.explanation_heading.configure(text=heading, bg=bg, fg=hfg)
        self.explanation_body.configure(text=card.explanation, bg=bg, fg=t["fg"])
        self.explanation_frame.pack(fill="x", pady=(14, 2))

    def _navigate(self, delta: int) -> None:
        if not self.deck:
            return
        new_idx = max(0, min(len(self.deck) - 1, self.current_index + delta))
        if new_idx != self.current_index:
            self.current_index = new_idx
            self._render_current_card()

    def _on_next_clicked(self) -> None:
        if not self.deck:
            return
        if self.current_index < len(self.deck) - 1:
            self._navigate(1)
            return

        if self.study_mode in ("quick25", "exam50"):
            pct = (
                (self.session_correct / self.session_answered * 100.0)
                if self.session_answered > 0
                else 0.0
            )
            retry = messagebox.askyesno(
                "Practice Set Complete",
                f"You answered {self.session_correct} of {self.session_answered} "
                f"questions correctly ({pct:.1f}%).\n\n"
                "Start a new random set?",
                parent=self,
            )
            if retry:
                self._rebuild_deck(reset_index=True)
        else:
            self.current_index = 0
            self._render_current_card()

    def _update_header_stats(self) -> None:
        stats = summarize_stats(self.all_cards, self.progress_map)
        self.header_subtitle.configure(
            text=(
                f"{stats['answered']}/{stats['total']} studied · "
                f"{stats['mastered']} mastered · "
                f"{stats['accuracy']:.0f}% accuracy · "
                f"Streak {self.store.get_streak()}"
            )
        )

    def _on_domain_changed(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        idx = self.domain_combo.current()
        self.domain_filter = "ALL" if idx <= 0 else DOMAINS[idx - 1]
        self._rebuild_deck(reset_index=True)

    def _on_mode_changed(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        idx = self.mode_combo.current()
        self.study_mode = STUDY_MODES[max(0, idx)][0]
        self._rebuild_deck(reset_index=True)

    def _on_search_changed(self) -> None:
        self.search_query = self.search_var.get()
        self._rebuild_deck(reset_index=True)

    def _clear_search(self) -> None:
        self.search_var.set("")
        self.card_surface.focus_set()

    def _clear_all_filters(self) -> None:
        self.domain_combo.current(0)
        self.mode_combo.current(0)
        self.domain_filter = "ALL"
        self.study_mode = "all"
        self.search_var.set("")
        self._rebuild_deck(reset_index=True)

    def _toggle_shuffle_deck(self) -> None:
        self.shuffle_deck = not self.shuffle_deck
        self.shuffle_deck_btn.configure(
            text="Shuffle Deck: On" if self.shuffle_deck else "Shuffle Deck: Off"
        )
        self._rebuild_deck(reset_index=True)

    def _toggle_shuffle_options(self) -> None:
        self.shuffle_options = not self.shuffle_options
        self.shuffle_opts_btn.configure(
            text="Mix A-D: On" if self.shuffle_options else "Mix A-D: Off"
        )
        if self.deck and not self.answered_this_view:
            self._render_current_card()

    def _toggle_flag(self) -> None:
        if not self.deck:
            return
        card = self.deck[self.current_index]
        prog = self.progress_map.get(card.id, CardProgress(card_id=card.id))
        updated = self.store.set_flagged(card.id, not prog.flagged)
        self.progress_map[card.id] = updated
        self._refresh_card_badges()

    def _toggle_theme(self) -> None:
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.theme_btn.configure(
            text="Theme: Dark" if self.theme_name == "dark" else "Theme: Light"
        )
        self._apply_theme()

    def _open_stats_dialog(self) -> None:
        self.progress_map = self.store.get_all_progress()
        stats = summarize_stats(self.all_cards, self.progress_map)
        domain_stats: dict[str, dict[str, int]] = stats["domains"]  # type: ignore[assignment]
        t = THEMES[self.theme_name]

        win = tk.Toplevel(self)
        win.title("CCST Domain Progress")
        win.geometry("620x580")
        win.configure(bg=t["bg"])
        win.transient(self)
        win.grab_set()

        summary = tk.Label(
            win,
            text=(
                f"Answered: {stats['answered']} / {stats['total']}   ·   "
                f"Mastered: {stats['mastered']}   ·   "
                f"Missed: {stats['review']}   ·   "
                f"Flagged: {stats['flagged']}\n"
                f"Accuracy: {stats['accuracy']:.1f}%   ·   "
                f"Streak: {self.store.get_streak()}   ·   "
                f"Best Streak: {self.store.get_best_streak()}"
            ),
            bg=t["surface"],
            fg=t["fg"],
            font=(self.font_family, 10),
            padx=14,
            pady=12,
            justify="left",
            anchor="w",
        )
        summary.pack(fill="x", padx=16, pady=(16, 10))

        for idx, dom in enumerate(DOMAINS, start=1):
            ds = domain_stats[dom]
            row = tk.Frame(win, bg=t["surface"], padx=14, pady=10, bd=1, relief="solid")
            row.pack(fill="x", padx=16, pady=5)

            top = tk.Frame(row, bg=t["surface"])
            top.pack(fill="x")
            tk.Label(
                top,
                text=dom,
                bg=t["surface"],
                fg=t["fg"],
                font=(self.font_family, 10, "bold"),
            ).pack(side="left")

            def study_domain(d_idx: int = idx) -> None:
                self.domain_combo.current(d_idx)
                self.mode_combo.current(0)
                self.domain_filter = DOMAINS[d_idx - 1]
                self.study_mode = "all"
                self._rebuild_deck(reset_index=True)
                win.destroy()

            tk.Button(
                top,
                text="Study",
                command=study_domain,
                bg=t["accent"],
                fg="#ffffff",
                relief="flat",
                padx=10,
                pady=2,
                cursor="hand2",
            ).pack(side="right")

            bar = ttk.Progressbar(row, mode="determinate", maximum=100.0)
            bar.configure(
                value=(ds["mastered"] / ds["total"] * 100.0) if ds["total"] else 0.0
            )
            bar.pack(fill="x", pady=6)

            tk.Label(
                row,
                text=(
                    f"{ds['mastered']} / {ds['total']} mastered  ·  "
                    f"{ds['answered']} attempted  ·  "
                    f"{ds['review']} missed  ·  "
                    f"{ds['flagged']} flagged"
                ),
                bg=t["surface"],
                fg=t["fg_muted"],
                font=(self.font_family, 9),
                anchor="w",
            ).pack(fill="x")

    def _confirm_reset(self) -> None:
        ok = messagebox.askyesno(
            "Reset Study Progress",
            "Clear all recorded attempts, mastery status, flags, and streaks?\n"
            "All 300 flashcards will remain intact.",
            parent=self,
        )
        if ok:
            self.store.reset_progress()
            self.session_answered = 0
            self.session_correct = 0
            self._rebuild_deck(reset_index=True)

    def _on_close(self) -> None:
        self.store.close()
        self.destroy()


def run_tk_gui(
    cards_path: Path | None = None, db_path: Path | None = None
) -> int:
    """Launch the cross-platform Tkinter flashcard GUI."""
    app = FlashcardTkApp(cards_path=cards_path, db_path=db_path)
    app.mainloop()
    return 0
