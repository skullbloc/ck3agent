"""A ruler's health as his window shows it: the window's word for it, his age and
his health traits. The number behind the word is in no reply. No estimate of when he dies: the game shows none, and none is made here."""
from __future__ import annotations

from typing import Any, Optional


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def health_view(row: Any) -> dict:
    """{health_in_words, age, health_traits} of a character row (query_character's). No trait list: no `health_traits`."""
    import parity_reads as _pr  # noqa: PLC0415 - the window's words, one table
    import ruler_health as _rh  # noqa: PLC0415 - it imports us
    row = row if isinstance(row, dict) else {}
    a, traits = _num(row.get("age")), row.get("traits")
    out: dict = {"health_in_words": _pr.health_shown(row) or "not read", "age": int(a) if a is not None else None}
    if isinstance(traits, list):
        out["health_traits"] = sorted({str(t.get("name")) for t in traits
                                       if isinstance(t, dict) and t.get("name") in _rh.HEALTH_TRAITS})
    return out
