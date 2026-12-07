"""Data models, deck loading, filtering, and SQLite progress persistence."""

from __future__ import annotations

import json
import os
import random
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

DOMAINS: tuple[str, ...] = (
    "1.0 Standards and Concepts",
    "2.0 Addressing and Subnet Formats",
    "3.0 Endpoints and Media Types",
    "4.0 Infrastructure",
    "5.0 Diagnosing Problems",
    "6.0 Security",
)

STUDY_MODES: tuple[tuple[str, str], ...] = (
    ("all", "All Cards (300)"),
    ("unanswered", "Unanswered Only"),
    ("review", "Needs Review (Missed)"),
    ("flagged", "Flagged Only"),
    ("quick25", "Quick Quiz (25 Cards)"),
    ("exam50", "Exam Simulation (50 Cards)"),
)


@dataclass(frozen=True)
class Flashcard:
    """Single multiple-choice flashcard for CCST Networking exam prep."""

    id: int
    domain: str
    objective: str
    question: str
    options: tuple[str, str, str, str]
    correct_index: int
    explanation: str


@dataclass
class CardProgress:
    """Persisted user study metrics for a single flashcard."""

    card_id: int
    attempts: int = 0
    correct: int = 0
    last_correct: int | None = None  # 1, 0, or None
    flagged: bool = False
    last_seen: str | None = None

    @property
    def mastered(self) -> bool:
        """Return True if the user answered correctly on the latest attempt."""
        return self.last_correct == 1

    @property
    def needs_review(self) -> bool:
        """Return True if the user missed the latest attempt."""
        return self.last_correct == 0


def default_cards_path() -> Path:
    """Return path to the bundled cards JSON file."""
    return Path(__file__).resolve().parent / "data" / "cards.json"


def default_db_path() -> Path:
    """Return OS-appropriate SQLite path for storing study progress."""
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        return base / "ccst-flashcards" / "progress.db"
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data) if xdg_data else Path.home() / ".local" / "share"
    return base / "ccst-flashcards" / "progress.db"


def load_cards(path: Path | None = None) -> list[Flashcard]:
    """Load and validate flashcards from JSON."""
    target = path or default_cards_path()
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("cards.json must contain a JSON array")

    cards: list[Flashcard] = []
    seen_ids: set[int] = set()
    for item in raw:
        card_id = int(item["id"])
        if card_id in seen_ids:
            raise ValueError(f"Duplicate card id: {card_id}")
        seen_ids.add(card_id)

        opts = tuple(str(o) for o in item["options"])
        if len(opts) != 4:
            raise ValueError(f"Card {card_id} must have exactly 4 options")
        if len(set(opts)) != 4:
            raise ValueError(f"Card {card_id} contains duplicate options")

        correct_index = int(item["correct_index"])
        if correct_index not in (0, 1, 2, 3):
            raise ValueError(f"Card {card_id} has invalid correct_index: {correct_index}")

        domain = str(item["domain"])
        if domain not in DOMAINS:
            raise ValueError(f"Card {card_id} has unknown domain: {domain}")

        cards.append(
            Flashcard(
                id=card_id,
                domain=domain,
                objective=str(item["objective"]).strip(),
                question=str(item["question"]).strip(),
                options=opts,  # type: ignore[arg-type]
                correct_index=correct_index,
                explanation=str(item["explanation"]).strip(),
            )
        )
    return cards


class ProgressStore:
    """SQLite-backed storage for card attempts, flags, and study stats."""

    def __init__(
        self, db_path: Path | None = None, check_same_thread: bool = True
    ) -> None:
        self.db_path = db_path or default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(self.db_path), check_same_thread=check_same_thread
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS card_progress (
                card_id INTEGER PRIMARY KEY,
                attempts INTEGER NOT NULL DEFAULT 0,
                correct INTEGER NOT NULL DEFAULT 0,
                last_correct INTEGER,
                flagged INTEGER NOT NULL DEFAULT 0,
                last_seen TEXT
            );
            CREATE TABLE IF NOT EXISTS study_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def get_all_progress(self) -> dict[int, CardProgress]:
        """Load progress rows keyed by card_id."""
        rows = self._conn.execute(
            "SELECT card_id, attempts, correct, last_correct, flagged, last_seen FROM card_progress"
        ).fetchall()
        return {
            int(r["card_id"]): CardProgress(
                card_id=int(r["card_id"]),
                attempts=int(r["attempts"]),
                correct=int(r["correct"]),
                last_correct=r["last_correct"],
                flagged=bool(r["flagged"]),
                last_seen=r["last_seen"],
            )
            for r in rows
        }

    def get_progress(self, card_id: int) -> CardProgress:
        """Return progress for a single card, or a default empty record."""
        row = self._conn.execute(
            "SELECT card_id, attempts, correct, last_correct, flagged, last_seen "
            "FROM card_progress WHERE card_id = ?",
            (card_id,),
        ).fetchone()
        if row is None:
            return CardProgress(card_id=card_id)
        return CardProgress(
            card_id=int(row["card_id"]),
            attempts=int(row["attempts"]),
            correct=int(row["correct"]),
            last_correct=row["last_correct"],
            flagged=bool(row["flagged"]),
            last_seen=row["last_seen"],
        )

    def record_answer(self, card_id: int, is_correct: bool) -> CardProgress:
        """Record an answer attempt for card_id and update streak."""
        self._conn.execute(
            """
            INSERT INTO card_progress (card_id, attempts, correct, last_correct, flagged, last_seen)
            VALUES (?, 1, ?, ?, 0, datetime('now'))
            ON CONFLICT(card_id) DO UPDATE SET
                attempts = card_progress.attempts + 1,
                correct = card_progress.correct + excluded.correct,
                last_correct = excluded.last_correct,
                last_seen = datetime('now')
            """,
            (card_id, 1 if is_correct else 0, 1 if is_correct else 0),
        )
        streak = self.get_streak()
        new_streak = streak + 1 if is_correct else 0
        self._set_meta("streak", str(new_streak))
        best = self.get_best_streak()
        if new_streak > best:
            self._set_meta("best_streak", str(new_streak))
        self._conn.commit()
        return self.get_progress(card_id)

    def set_flagged(self, card_id: int, flagged: bool) -> CardProgress:
        """Toggle or set the flagged state for a card."""
        self._conn.execute(
            """
            INSERT INTO card_progress (card_id, attempts, correct, last_correct, flagged, last_seen)
            VALUES (?, 0, 0, NULL, ?, NULL)
            ON CONFLICT(card_id) DO UPDATE SET
                flagged = excluded.flagged
            """,
            (card_id, 1 if flagged else 0),
        )
        self._conn.commit()
        return self.get_progress(card_id)

    def reset_progress(self) -> None:
        """Clear all attempts, mastery, and streak history while keeping cards intact."""
        self._conn.execute("DELETE FROM card_progress")
        self._conn.execute("DELETE FROM study_meta")
        self._conn.commit()

    def _get_meta(self, key: str, default: str = "0") -> str:
        row = self._conn.execute(
            "SELECT value FROM study_meta WHERE key = ?", (key,)
        ).fetchone()
        return str(row["value"]) if row is not None else default

    def _set_meta(self, key: str, value: str) -> None:
        self._conn.execute(
            """
            INSERT INTO study_meta (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )

    def get_streak(self) -> int:
        return int(self._get_meta("streak", "0"))

    def get_best_streak(self) -> int:
        return int(self._get_meta("best_streak", "0"))


def build_deck(
    cards: Sequence[Flashcard],
    progress_map: dict[int, CardProgress],
    domain_filter: str = "ALL",
    mode: str = "all",
    search_query: str = "",
    shuffle: bool = False,
    rng: random.Random | None = None,
) -> list[Flashcard]:
    """Filter and order flashcards according to domain, mode, search, and shuffle."""
    filtered: list[Flashcard] = []
    query = search_query.strip().lower()

    for card in cards:
        if domain_filter != "ALL" and card.domain != domain_filter:
            continue

        prog = progress_map.get(card.id)
        if mode == "unanswered" and prog is not None and prog.attempts > 0:
            continue
        if mode == "review" and (prog is None or not prog.needs_review):
            continue
        if mode == "flagged" and (prog is None or not prog.flagged):
            continue

        if query:
            haystack = " ".join(
                (str(card.id), card.domain, card.objective, card.question, *card.options)
            ).lower()
            if query not in haystack:
                continue

        filtered.append(card)

    random_gen = rng or random.Random()
    if mode in ("quick25", "exam50"):
        limit = 25 if mode == "quick25" else 50
        shuffled = list(filtered)
        random_gen.shuffle(shuffled)
        return shuffled[:limit]

    if shuffle:
        shuffled = list(filtered)
        random_gen.shuffle(shuffled)
        return shuffled

    return filtered


def summarize_stats(
    cards: Sequence[Flashcard], progress_map: dict[int, CardProgress]
) -> dict[str, object]:
    """Compute overall and per-domain study statistics."""
    total = len(cards)
    answered = 0
    mastered = 0
    review = 0
    flagged = 0
    attempts_sum = 0
    correct_sum = 0

    domain_stats: dict[str, dict[str, int]] = {
        d: {"total": 0, "answered": 0, "mastered": 0, "review": 0, "flagged": 0}
        for d in DOMAINS
    }

    for card in cards:
        d_stat = domain_stats[card.domain]
        d_stat["total"] += 1
        prog = progress_map.get(card.id)
        if prog is None:
            continue
        if prog.flagged:
            flagged += 1
            d_stat["flagged"] += 1
        if prog.attempts > 0:
            answered += 1
            d_stat["answered"] += 1
            attempts_sum += prog.attempts
            correct_sum += prog.correct
        if prog.mastered:
            mastered += 1
            d_stat["mastered"] += 1
        elif prog.needs_review:
            review += 1
            d_stat["review"] += 1

    accuracy = (correct_sum / attempts_sum * 100.0) if attempts_sum > 0 else 0.0
    return {
        "total": total,
        "answered": answered,
        "mastered": mastered,
        "review": review,
        "flagged": flagged,
        "attempts": attempts_sum,
        "correct": correct_sum,
        "accuracy": accuracy,
        "domains": domain_stats,
    }


def present_options(
    card: Flashcard, shuffle_options: bool = True, rng: random.Random | None = None
) -> tuple[tuple[str, str, str, str], int]:
    """Return display options and the corresponding correct option index."""
    if not shuffle_options:
        return card.options, card.correct_index
    random_gen = rng or random.Random()
    indices = [0, 1, 2, 3]
    random_gen.shuffle(indices)
    new_options = tuple(card.options[i] for i in indices)
    new_correct = indices.index(card.correct_index)
    return new_options, new_correct  # type: ignore[return-value]
