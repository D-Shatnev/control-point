"""Lazy morphology helpers shared by PPR stage classification and calculation."""

from __future__ import annotations

from functools import cache

from pymorphy3 import MorphAnalyzer


@cache
def get_morphology() -> MorphAnalyzer:
    """Create the expensive morphology analyzer only when stage text is processed."""
    return MorphAnalyzer()


def is_noun(word: str) -> bool:
    """Return whether the first morphology parse classifies a word as a noun."""
    return "NOUN" in get_morphology().parse(word)[0].tag


def lemma(word: str) -> str:
    """Return the first morphology parse in its normal form."""
    return get_morphology().parse(word)[0].normal_form
