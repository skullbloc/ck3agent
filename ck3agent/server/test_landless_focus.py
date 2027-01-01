"""A ruler without land takes no lifestyle focus of a ruler with land."""
import pytest

import redesign as R
from test_ai_terms import _blocks, _files, needs_game
from test_ready_calls_asked import ME, Rig


def _sent(monkeypatch, maa):
    rig = Rig(monkeypatch, {"query_lifestyle": {"success": True, "current_focus": None, "focus_date_set": None, "game_date": "1080.1.1"},
                            "query_maa_types": maa})
    rig.call("do", {"intent": "lifestyle", "args": {"focus": "stewardship_wealth_focus"}})
    return [a for a, _p in rig.sent if a == "set_lifestyle_focus"]


@needs_game
def test_the_game_shows_no_landed_focus_to_an_adventurer():
    focuses = _files("focuses")
    for f in R.RULER_FOCUSES:
        assert "government_is_landless_adventurer" in _blocks(focuses[f])["is_valid"], f


def test_a_landed_ruler_is_sent_one(monkeypatch):
    assert _sent(monkeypatch, {"success": True, "government": "feudal_government", "types": []})


@pytest.mark.parametrize("maa", [{"success": True, "government": "landless_adventurer_government", "types": []}, {"success": True, "types": []},
                                 {"success": False, "error": "timeout"}])
def test_an_adventurer_and_a_ruler_whose_government_did_not_read_are_not(monkeypatch, maa):
    assert not _sent(monkeypatch, maa)
