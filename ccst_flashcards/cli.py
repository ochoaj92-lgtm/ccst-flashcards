"""CLI and cross-platform GUI entry point for CCST Networking Flashcards."""

from __future__ import annotations

import argparse
import os
import sys

from .model import ProgressStore, load_cards, summarize_stats


def _gtk_available() -> bool:
    """Return True if GTK4 + Libadwaita bindings and a display backend can be used."""
    if os.name == "nt":
        return False
    if not (
        os.environ.get("DISPLAY")
        or os.environ.get("WAYLAND_DISPLAY")
        or os.environ.get("BROADWAY_DISPLAY")
    ):
        return False
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gtk  # noqa: F401

        return bool(Gtk.init_check())
    except Exception:
        return False


def _tk_available() -> bool:
    """Return True if Python's standard Tkinter GUI toolkit is installed."""
    try:
        import tkinter  # noqa: F401

        return True
    except Exception:
        return False


def select_ui_backend(requested: str = "auto") -> str:
    """Choose the best UI backend ('gtk', 'tk', or 'web') for the host OS."""
    if requested != "auto":
        return requested
    if _gtk_available():
        return "gtk"
    if _tk_available():
        return "tk"
    return "web"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ccst-flashcards",
        description="Cisco CCST Networking (100-150) 300-Card Study App",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print current study progress and domain breakdown to stdout, then exit.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Validate the bundled 300-card deck and exit.",
    )
    parser.add_argument(
        "--ui",
        choices=("auto", "gtk", "tk", "web"),
        default="auto",
        help="Choose UI frontend: auto (default), gtk (Linux GTK4), tk (Windows/cross-platform), or web (local browser).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Port for --ui web (default: automatic free port on 127.0.0.1).",
    )
    args, remaining = parser.parse_known_args(argv)

    if args.verify:
        cards = load_cards()
        print(f"Verified {len(cards)} flashcards successfully.")
        return 0

    if args.stats:
        cards = load_cards()
        store = ProgressStore()
        try:
            stats = summarize_stats(cards, store.get_all_progress())
            print(
                f"Cards: {stats['total']} | Answered: {stats['answered']} | "
                f"Mastered: {stats['mastered']} | Review: {stats['review']} | "
                f"Flagged: {stats['flagged']} | Accuracy: {stats['accuracy']:.1f}% | "
                f"Streak: {store.get_streak()} (Best: {store.get_best_streak()})"
            )
            for dom, ds in stats["domains"].items():  # type: ignore[union-attr]
                print(
                    f"  {dom}: {ds['mastered']}/{ds['total']} mastered, "
                    f"{ds['answered']} attempted, {ds['review']} missed"
                )
        finally:
            store.close()
        return 0

    backend = select_ui_backend(args.ui)
    if backend == "gtk":
        from .app import run_gui

        return run_gui([sys.argv[0], *remaining])
    if backend == "tk":
        from .tk_app import run_tk_gui

        return run_tk_gui()

    from .web_app import run_web_gui

    return run_web_gui(port=args.port)


if __name__ == "__main__":
    raise SystemExit(main())
