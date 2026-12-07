"""Compile and validate the 300 Cisco CCST Networking flashcards into cards.json."""

from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from domains import (  # noqa: E402
    d1_standards,
    d2_addressing,
    d3_endpoints,
    d4_infrastructure,
    d5_diagnosing,
    d6_security,
)

DOMAIN_MODULES = (
    d1_standards,
    d2_addressing,
    d3_endpoints,
    d4_infrastructure,
    d5_diagnosing,
    d6_security,
)


def build() -> Path:
    rng = random.Random(20261207)
    output_cards: list[dict[str, object]] = []
    seen_questions: set[str] = set()
    card_id = 1

    # Balance correct_index across 0, 1, 2, 3 evenly across all 300 cards.
    target_slots = [0, 1, 2, 3] * 75
    rng.shuffle(target_slots)

    for mod in DOMAIN_MODULES:
        domain = mod.DOMAIN
        for objective, question, correct_answer, distractors, explanation in mod.CARDS:
            q_clean = question.strip()
            if q_clean.lower() in seen_questions:
                raise ValueError(f"Duplicate question detected: {q_clean}")
            seen_questions.add(q_clean.lower())

            if len(distractors) != 3:
                raise ValueError(f"Expected 3 distractors for card {card_id}: {q_clean}")

            all_opts = [correct_answer.strip(), *(d.strip() for d in distractors)]
            if len(set(all_opts)) != 4:
                raise ValueError(f"Duplicate options on card {card_id}: {all_opts}")

            target_idx = target_slots[card_id - 1]
            distractor_list = [d.strip() for d in distractors]
            rng.shuffle(distractor_list)
            options = list(distractor_list)
            options.insert(target_idx, correct_answer.strip())

            output_cards.append(
                {
                    "id": card_id,
                    "domain": domain,
                    "objective": objective.strip(),
                    "question": q_clean,
                    "options": options,
                    "correct_index": target_idx,
                    "explanation": explanation.strip(),
                }
            )
            card_id += 1

    if len(output_cards) != 300:
        raise ValueError(f"Expected 300 cards, got {len(output_cards)}")

    out_path = ROOT / "ccst_flashcards" / "data" / "cards.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output_cards, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    domain_counts = Counter(c["domain"] for c in output_cards)
    idx_counts = Counter(c["correct_index"] for c in output_cards)
    print(f"Generated {len(output_cards)} cards -> {out_path}")
    print("Domain breakdown:", dict(domain_counts))
    print("Correct index distribution:", dict(idx_counts))
    return out_path


if __name__ == "__main__":
    build()
