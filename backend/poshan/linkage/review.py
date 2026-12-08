"""Worker / supervisor review of uncertain record pairs ("क्या यह वही बच्चा है?").

Pairs are grouped so each card asks about one enrolled child versus one other cluster or record.
A confirm merges the right-hand side into the left child; a reject keeps them apart permanently.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

Decision = Literal["same", "different", "skip"]

FIELD_LABELS_HI = {
    "given_name": "नाम",
    "dob": "जन्मतिथि",
    "household": "माता/पिता/फ़ोन",
    "sex": "लिंग",
    "awc": "केंद्र",
}
SOURCE_LABELS = {
    "pt": "Poshan Tracker",
    "frs": "FRS",
    "ekavach": "eKavach",
    "uwin": "U-WIN",
    "family_id": "Family ID",
}


def question_hi(kind: str) -> str:
    return "क्या यह वही परिवार है?" if kind == "family" else "क्या यह वही बच्चा है?"


@dataclass
class ReviewCard:
    card_id: str
    left_child: str
    right_child: str | None
    right_src_ids: list[str]
    probability: float
    kind: str
    left: dict[str, Any]
    right: dict[str, Any]
    agreements: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id,
            "left_child": self.left_child,
            "right_child": self.right_child,
            "right_src_ids": self.right_src_ids,
            "probability": self.probability,
            "question_hi": question_hi(self.kind),
            "question_en": "Is this the same family?" if self.kind == "family" else "Is this the same child?",
            "left": self.left,
            "right": self.right,
            "agreements": self.agreements,
        }


def _agreement(level: int, comparison: str) -> str:
    # gamma: -1 null, 0 else (disagree), higher = closer agreement (top level = exact)
    if level < 0:
        return "missing"
    if level == 0:
        return "differs"
    top = {"given_name": 4, "dob": 5, "household": 4, "sex": 1, "awc": 1}[comparison]
    return "same" if level >= top else "similar"


def build_cards(pairs: Iterable[dict[str, Any]]) -> list[ReviewCard]:
    """Collapse raw pair rows into one card per (enrolled child, other side)."""
    cards: dict[tuple[str, str], ReviewCard] = {}
    for p in pairs:
        left_child = p["left"]["golden_id"]
        right_key = p["right"]["golden_id"] or p["right"]["src_id"]
        # one card per unordered pair of children (A-B and B-A are the same question)
        key = (min(left_child, right_key), max(left_child, right_key)) if p["right"]["golden_id"] else (left_child, right_key)
        if key in cards:
            card = cards[key]
            if p["right"]["src_id"] not in card.right_src_ids and not p["right"]["golden_id"]:
                card.right_src_ids.append(p["right"]["src_id"])
            card.probability = max(card.probability, p["match_probability"])
            continue
        cards[key] = ReviewCard(
            card_id=f"RC-{len(cards) + 1:03d}",
            left_child=left_child,
            right_child=p["right"]["golden_id"],
            right_src_ids=[p["right"]["src_id"]],
            probability=p["match_probability"],
            kind=p.get("question", "child"),
            left={**p["left"], "source_label": SOURCE_LABELS.get(p["left"]["source"], p["left"]["source"])},
            right={**p["right"], "source_label": SOURCE_LABELS.get(p["right"]["source"], p["right"]["source"])},
            agreements={k: _agreement(int(v), k) for k, v in p.get("gamma", {}).items()},
        )
    return sorted(cards.values(), key=lambda c: -c.probability)


@dataclass
class MergeResult:
    merged: bool
    keep_child: str
    absorbed_child: str | None
    moved_src_ids: list[str]


def apply_decision(card: ReviewCard, decision: Decision, src_to_child: dict[str, str | None]) -> MergeResult:
    """Apply a review decision to the source->child map (mutates it). Returns what moved."""
    if decision != "same":
        return MergeResult(False, card.left_child, None, [])
    moved: list[str] = []
    if card.right_child:
        for sid, cid in src_to_child.items():
            if cid == card.right_child:
                src_to_child[sid] = card.left_child
                moved.append(sid)
    else:
        for sid in card.right_src_ids:
            src_to_child[sid] = card.left_child
            moved.append(sid)
    return MergeResult(True, card.left_child, card.right_child, sorted(moved))
