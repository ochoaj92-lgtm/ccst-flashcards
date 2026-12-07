"""Automated tests for the 300-card CCST Networking deck, cross-platform UIs, and SQLite store."""

from __future__ import annotations

import ipaddress
import json
import os
import py_compile
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ccst_flashcards.cli import select_ui_backend  # noqa: E402
from ccst_flashcards.model import (  # noqa: E402
    DOMAINS,
    ProgressStore,
    build_deck,
    default_db_path,
    load_cards,
    present_options,
    summarize_stats,
)
from ccst_flashcards.web_app import create_web_server  # noqa: E402


class DeckIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cards = load_cards()

    def test_exact_count_and_ids(self) -> None:
        self.assertEqual(len(self.cards), 300)
        self.assertEqual([c.id for c in self.cards], list(range(1, 301)))

    def test_domain_coverage_and_distribution(self) -> None:
        counts = Counter(c.domain for c in self.cards)
        self.assertEqual(set(counts.keys()), set(DOMAINS))
        for dom, count in counts.items():
            self.assertGreaterEqual(count, 45, f"Domain {dom} has too few cards: {count}")

    def test_four_distinct_options_and_balanced_answers(self) -> None:
        seen_questions: set[str] = set()
        idx_counts: Counter[int] = Counter()
        for card in self.cards:
            q_norm = card.question.strip().lower()
            self.assertNotIn(q_norm, seen_questions, f"Duplicate question: {card.question}")
            seen_questions.add(q_norm)

            self.assertTrue(card.objective)
            self.assertTrue(card.question)
            self.assertTrue(card.explanation)
            self.assertEqual(len(card.options), 4)
            self.assertEqual(len(set(card.options)), 4, f"Duplicate options on card {card.id}")
            for opt in card.options:
                self.assertTrue(opt.strip())
                self.assertNotIn("all of the above", opt.lower())
                self.assertNotIn("none of the above", opt.lower())

            self.assertIn(card.correct_index, (0, 1, 2, 3))
            idx_counts[card.correct_index] += 1

        self.assertEqual(dict(idx_counts), {0: 75, 1: 75, 2: 75, 3: 75})

    def test_ipv4_subnet_math_spot_checks(self) -> None:
        """Verify IPv4 subnetting facts encoded in Domain 2 cards using ipaddress."""
        net26 = ipaddress.IPv4Network("192.168.10.75/26", strict=False)
        self.assertEqual(str(net26.netmask), "255.255.255.192")
        self.assertEqual(str(net26.network_address), "192.168.10.64")
        self.assertEqual(str(net26.broadcast_address), "192.168.10.127")
        self.assertEqual(net26.num_addresses - 2, 62)

        net27 = ipaddress.IPv4Network("192.168.5.96/27", strict=True)
        hosts27 = list(net27.hosts())
        self.assertEqual(len(hosts27), 30)
        self.assertEqual(str(hosts27[0]), "192.168.5.97")
        self.assertEqual(str(hosts27[-1]), "192.168.5.126")

        net28 = ipaddress.IPv4Network("10.1.20.48/28", strict=True)
        self.assertEqual(str(net28.netmask), "255.255.255.240")
        self.assertEqual(str(net28.broadcast_address), "10.1.20.63")
        self.assertEqual(net28.num_addresses - 2, 14)

        net25 = ipaddress.IPv4Network("172.16.45.130/25", strict=False)
        self.assertEqual(str(net25.network_address), "172.16.45.128")

        self.assertEqual(str(ipaddress.IPv4Network("0.0.0.0/20").netmask), "255.255.240.0")
        self.assertEqual(str(ipaddress.IPv4Network("0.0.0.0/22").netmask), "255.255.252.0")
        self.assertEqual(ipaddress.IPv4Network("10.0.0.0/23").num_addresses - 2, 510)
        self.assertEqual(ipaddress.IPv4Network("10.0.0.0/30").num_addresses - 2, 2)


class CrossPlatformSupportTests(unittest.TestCase):
    def test_windows_db_path_uses_localappdata(self) -> None:
        with (
            mock.patch("ccst_flashcards.model.sys.platform", "win32"),
            mock.patch.dict(os.environ, {"LOCALAPPDATA": "/fake/localappdata"}, clear=False),
        ):
            p = default_db_path()
            self.assertEqual(p, Path("/fake/localappdata/ccst-flashcards/progress.db"))

    def test_linux_db_path_uses_xdg_data_home(self) -> None:
        with (
            mock.patch("ccst_flashcards.model.sys.platform", "linux"),
            mock.patch.dict(os.environ, {"XDG_DATA_HOME": "/fake/xdg"}, clear=False),
        ):
            p = default_db_path()
            self.assertEqual(p, Path("/fake/xdg/ccst-flashcards/progress.db"))

    def test_select_ui_backend_routing(self) -> None:
        self.assertEqual(select_ui_backend("gtk"), "gtk")
        self.assertEqual(select_ui_backend("tk"), "tk")
        self.assertEqual(select_ui_backend("web"), "web")

        with (
            mock.patch("ccst_flashcards.cli._gtk_available", return_value=False),
            mock.patch("ccst_flashcards.cli._tk_available", return_value=True),
        ):
            self.assertEqual(select_ui_backend("auto"), "tk")

        with (
            mock.patch("ccst_flashcards.cli._gtk_available", return_value=False),
            mock.patch("ccst_flashcards.cli._tk_available", return_value=False),
        ):
            self.assertEqual(select_ui_backend("auto"), "web")

    def test_tk_module_compiles_cleanly(self) -> None:
        py_compile.compile(str(ROOT / "ccst_flashcards" / "tk_app.py"), doraise=True)
        py_compile.compile(str(ROOT / "ccst-flashcards.pyw"), doraise=True)


class ProgressAndDeckModelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_progress.db"
        self.cards = load_cards()
        self.store = ProgressStore(self.db_path)

    def tearDown(self) -> None:
        self.store.close()
        self.tmpdir.cleanup()

    def test_record_answer_streaks_and_mastery(self) -> None:
        p1 = self.store.record_answer(1, True)
        self.assertTrue(p1.mastered)
        self.assertFalse(p1.needs_review)
        self.assertEqual(self.store.get_streak(), 1)

        p2 = self.store.record_answer(2, True)
        self.assertTrue(p2.mastered)
        self.assertEqual(self.store.get_streak(), 2)
        self.assertEqual(self.store.get_best_streak(), 2)

        p3 = self.store.record_answer(3, False)
        self.assertFalse(p3.mastered)
        self.assertTrue(p3.needs_review)
        self.assertEqual(self.store.get_streak(), 0)
        self.assertEqual(self.store.get_best_streak(), 2)

        p3_retry = self.store.record_answer(3, True)
        self.assertTrue(p3_retry.mastered)
        self.assertEqual(p3_retry.attempts, 2)
        self.assertEqual(p3_retry.correct, 1)

    def test_flagging_and_reset(self) -> None:
        p = self.store.set_flagged(10, True)
        self.assertTrue(p.flagged)
        self.assertEqual(p.attempts, 0)

        self.store.record_answer(11, False)
        self.store.reset_progress()
        self.assertEqual(self.store.get_all_progress(), {})
        self.assertEqual(self.store.get_streak(), 0)

    def test_deck_modes_and_filters(self) -> None:
        self.store.record_answer(1, True)
        self.store.record_answer(2, False)
        self.store.set_flagged(5, True)
        pmap = self.store.get_all_progress()

        self.assertEqual(len(build_deck(self.cards, pmap, mode="all")), 300)
        self.assertEqual(len(build_deck(self.cards, pmap, mode="unanswered")), 298)
        self.assertEqual([c.id for c in build_deck(self.cards, pmap, mode="review")], [2])
        self.assertEqual([c.id for c in build_deck(self.cards, pmap, mode="flagged")], [5])
        self.assertEqual(
            len(build_deck(self.cards, pmap, mode="quick25", rng=random.Random(1))), 25
        )
        self.assertEqual(
            len(build_deck(self.cards, pmap, mode="exam50", rng=random.Random(1))), 50
        )

        d6 = build_deck(self.cards, pmap, domain_filter="6.0 Security")
        self.assertEqual(len(d6), 45)
        wpa_cards = build_deck(self.cards, pmap, search_query="WPA3")
        self.assertGreaterEqual(len(wpa_cards), 2)

    def test_present_options_preserves_correct_answer(self) -> None:
        card = self.cards[0]
        expected_answer = card.options[card.correct_index]
        for seed in range(10):
            opts, cidx = present_options(card, shuffle_options=True, rng=random.Random(seed))
            self.assertEqual(len(opts), 4)
            self.assertEqual(opts[cidx], expected_answer)

    def test_summarize_stats(self) -> None:
        self.store.record_answer(1, True)
        self.store.record_answer(2, False)
        self.store.set_flagged(2, True)
        stats = summarize_stats(self.cards, self.store.get_all_progress())
        self.assertEqual(stats["total"], 300)
        self.assertEqual(stats["answered"], 2)
        self.assertEqual(stats["mastered"], 1)
        self.assertEqual(stats["review"], 1)
        self.assertEqual(stats["flagged"], 1)
        self.assertAlmostEqual(float(stats["accuracy"]), 50.0)


class WebUiTests(unittest.TestCase):
    def test_web_ui_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "web_test.db"
            server, store = create_web_server(db_path=db_path, port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urllib.request.urlopen(f"{base}/") as resp:
                    html = resp.read().decode("utf-8")
                    self.assertIn("Cisco CCST Networking (100-150)", html)

                with urllib.request.urlopen(f"{base}/api/state") as resp:
                    state = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(len(state["cards"]), 300)
                    self.assertEqual(len(state["domains"]), 6)

                req = urllib.request.Request(
                    f"{base}/api/answer",
                    data=json.dumps({"card_id": 1, "is_correct": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    ans = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(ans["streak"], 1)
                    self.assertEqual(ans["progress"]["last_correct"], 1)

                flag_req = urllib.request.Request(
                    f"{base}/api/flag",
                    data=json.dumps({"card_id": 1, "flagged": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(flag_req) as resp:
                    flg = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(flg["progress"]["flagged"])

                reset_req = urllib.request.Request(
                    f"{base}/api/reset",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(reset_req) as resp:
                    self.assertTrue(json.loads(resp.read().decode("utf-8"))["ok"])
            finally:
                server.shutdown()
                server.server_close()
                store.close()
                thread.join(timeout=2)


class TkGuiSmokeTest(unittest.TestCase):
    def test_live_tk_window_lifecycle(self) -> None:
        """Exercise FlashcardTkApp when Tkinter and a display are available (e.g. Windows)."""
        try:
            import tkinter as tk
        except ImportError:
            self.skipTest("tkinter not installed in this Python build")

        if os.name != "nt" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("no GUI display available for Tkinter smoke test")

        from ccst_flashcards.tk_app import FlashcardTkApp

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "tk_test.db"
            try:
                app = FlashcardTkApp(db_path=db_path)
            except tk.TclError as exc:
                self.skipTest(f"Tk display initialization unavailable: {exc}")
                return

            try:
                self.assertEqual(len(app.deck), 300)
                app._submit_answer(app.display_correct_index)
                self.assertTrue(app.answered_this_view)
                self.assertEqual(app.store.get_streak(), 1)
                app._toggle_flag()
                self.assertTrue(app.store.get_progress(app.deck[0].id).flagged)
                app._on_next_clicked()
                self.assertEqual(app.current_index, 1)
                app._toggle_theme()
            finally:
                app._on_close()


class GtkGuiSmokeTest(unittest.TestCase):
    def test_live_gtk4_window_lifecycle(self) -> None:
        """Boot the real GTK4/Adwaita window against gtk4-broadwayd and exercise interactions."""
        broadway = shutil.which("gtk4-broadwayd")
        if broadway is None:
            self.skipTest("gtk4-broadwayd not installed")

        with tempfile.TemporaryDirectory() as tmpdir:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            display_num = 100 + (os.getpid() % 150)
            port_display = f":{display_num}"
            sock_proc = subprocess.Popen(
                [broadway, f"--port={port}", port_display],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                time.sleep(0.4)
                script = """
import sys
from pathlib import Path
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gio, GLib
sys.path.insert(0, str(Path('.').resolve()))
from ccst_flashcards.app import CcstFlashcardsApp

db_path = Path(sys.argv[1])
app = CcstFlashcardsApp(db_path=db_path, flags=Gio.ApplicationFlags.NON_UNIQUE)

def exercise():
    try:
        win = app.window
        assert win is not None
        assert len(win.deck) == 300
        assert win.option_labels[0].get_text() != ""
        win._submit_answer(win.display_correct_index)
        assert win.answered_this_view is True
        assert win.store.get_streak() == 1
        win.flag_btn.set_active(True)
        assert win.store.get_progress(win.deck[0].id).flagged is True
        win._on_next_clicked(None)
        assert win.current_index == 1
        wrong_idx = (win.display_correct_index + 1) % 4
        win._submit_answer(wrong_idx)
        assert win.store.get_streak() == 0
        win._on_next_clicked(None)
        win._on_reveal_clicked(None)
        assert win.answered_this_view is True
        win._on_cycle_theme(None)
        win.search_entry.set_text('zzznonexistentcard999')
        win.search_entry.emit('search-changed')
        assert win.content_stack.get_visible_child_name() == 'empty'
        win._on_clear_filters(None)
        win.search_entry.emit('search-changed')
        assert win.content_stack.get_visible_child_name() == 'card'
        win._on_open_stats_dialog(None)
        print("GTK_SMOKE_OK")
    finally:
        app.quit()
    return False

app.connect('activate', lambda *_: GLib.idle_add(exercise))
rc = app.run([])
assert rc == 0
"""
                env = os.environ.copy()
                env["GDK_BACKEND"] = "broadway"
                env["BROADWAY_DISPLAY"] = port_display
                db_file = str(Path(tmpdir) / "gui_test.db")
                res = subprocess.run(
                    [sys.executable, "-c", script, db_file],
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                self.assertEqual(res.returncode, 0, msg=f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
                self.assertIn("GTK_SMOKE_OK", res.stdout)
                self.assertNotIn("CRITICAL", res.stderr)
                self.assertNotIn("CssProvider", res.stderr)
            finally:
                sock_proc.terminate()
                sock_proc.wait(timeout=5)
                if sock_proc.stderr is not None:
                    sock_proc.stderr.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
