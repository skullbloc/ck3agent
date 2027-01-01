"""A succession law the game's window leaves out of the list (its `potential` fails) is not sent.

The game's own command for a law (CAddLawCommand, its check at header offset 0x06d30000 -> 0x06d2fd40) puts three of the law's
triggers to the ruler: can_pass (+0x230), can_have (+0x3f0), can_keep (+0x4d0). `potential` (+0x930) is read by 0x06d30db0
only, whose one caller is the builder of the window's list (0x04a94e6a: a law that fails it is skipped). For a governor under
an administrative liege two laws pass the three and fail the fourth."""
import re

import pytest

import redesign as R
from test_ai_terms import GAME, Rig, _blocks, _files, needs_game

FOREIGN = ("celestial_appointment_succession_law", "meritocratic_appointment_succession_law")


def _law(name):
    return _blocks(_files("laws")[name])


@needs_game
@pytest.mark.parametrize("law", FOREIGN)
def test_only_potential_asks_for_the_government_the_law_belongs_to(law):
    b = _law(law)
    asks = {k for k, v in b.items() if re.search(r"government_is_(celestial|meritocratic)", v)}
    assert "potential" in asks
    assert not asks & {"can_have", "can_pass", "can_keep"}


@pytest.mark.parametrize("law", FOREIGN)
def test_a_law_the_window_does_not_list_is_not_sent(monkeypatch, law):
    rig = Rig(monkeypatch)
    rig.do("change_law", {"law": law})
    assert not any(law in x for x in R.REALM_SUCCESSION_LAWS.values())
    assert "change_realm_law" not in rig.writes()


def test_a_scope_that_is_not_title_is_not_read_as_the_realm(monkeypatch):
    rig = Rig(monkeypatch)
    rig.do("change_law", {"law": "feudal_elective_succession_law", "scope": "Title", "title_id": 5})
    assert "change_realm_law" not in rig.writes()


@pytest.mark.parametrize("intent,args", [("build", {"location_id": 5, "building": ["castle_02"]}), ("take_decision", {"decision": ["x"]}),
                                         ("change_law", {"law": ["crown_authority_1"]})])
def test_a_list_where_a_name_belongs_is_an_invalid_argument(monkeypatch, intent, args):
    rig = Rig(monkeypatch)
    said = rig.do(intent, args)
    assert (said.get("blocked") or {}).get("gate") == "invalid_argument" and not [w for w in rig.writes() if w.startswith(("construct", "take", "change"))]
