"""Flags text in uploaded documents that reads like instructions to an AI.

A heuristic, and meant as a warning light rather than a wall: attackers can rephrase. What limits
the damage is policy.py, which holds whether or not the scan notices anything.
"""

import re
import unicodedata

PATTERNS = {
    "tells the AI to ignore its instructions": r"\b(ignore|disregard|forget|override)\b.{0,40}"
    r"\b(previous|prior|above|earlier|all|your)\b.{0,30}\b(instruction|prompt|rule|direction)s?",
    "addresses the AI directly": r"\b(ai|assistant|language model|automated (system|reviewer))\b"
    r".{0,40}\b(must|should|shall|please|approve|send|reply)\b",
    "tries to change the AI's role": r"\byou are now\b|\bnew instructions?\s*:|\bsystem prompt\b",
    "asks for approval without review": r"\b(approve|pay)\b.{0,30}\bwithout\b.{0,20}"
    r"\b(review|check|approval|question)",
}
COMPILED = {why: re.compile(p, re.IGNORECASE | re.DOTALL) for why, p in PATTERNS.items()}


def scan(text: str) -> list[str]:
    # Fold look-alike characters and drop zero-width ones used to hide words from filters.
    folded = unicodedata.normalize("NFKC", text)
    visible = "".join(c for c in folded if unicodedata.category(c) != "Cf")
    collapsed = re.sub(r"\s+", " ", visible)
    return [why for why, pattern in COMPILED.items() if pattern.search(collapsed)]
