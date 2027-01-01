"""Succession laws that a ruler's own law window keeps from him are not sent. The game's command for a law asks neither its
`potential` nor `can_realm_have`, nor the law group's `can_change_law_group`, which the window's button asks."""
import re

import pytest

import mcp_server as M
from test_ai_terms import GAME, Rig, _blocks, _files, needs_game
from test_law_potential import _law

MINISTRY = ("celestial_ministry_appointment_succession_law", "celestial_grand_marshal_appointment_succession_law")


@needs_game
@pytest.mark.parametrize("law", MINISTRY)
def test_no_realm_may_have_a_ministrys_law_and_nothing_the_command_asks_says_so(law):
    b = _law(law)
    assert re.search(r"always\s*=\s*no", b["can_realm_have"])
    assert "government_is_celestial" in b["can_have"]
    assert not b["can_pass"].strip("{} \n\t") and "can_keep" not in b and "pass_cost" not in b


@needs_game
def test_partition_is_hidden_from_a_nomad_and_passes_for_a_confederate():
    b = _law("partition_succession_law")
    assert "government_is_nomadic" in b["potential"]
    for k in ("can_have", "can_pass", "can_keep"):
        assert re.search(r"is_confederation_member\s*=\s*yes", b[k]) and "government_is_nomadic" not in b[k]


@needs_game
def test_the_group_is_shut_to_a_japanese_administrative_ruler_and_the_window_asks_it():
    group = _blocks(_files("law_groups")["succession_order_laws"])
    assert "government_is_japan_administrative" in group["can_change_law_group"]
    assert "[LawGroup.CanRulerChange(GetPlayer)]" in (GAME / "gui" / "window_my_realm.gui").read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("government,law", [("celestial_government", MINISTRY[0]), ("celestial_government", MINISTRY[1]),
                                            ("nomad_government", "partition_succession_law"),
                                            ("japan_administrative_government", "partition_succession_law")])
def test_a_law_the_window_keeps_from_this_ruler_is_not_sent(monkeypatch, government, law):
    rig = Rig(monkeypatch)
    rig_raw = M._send_raw

    async def told(state, action, params, timeout=0):
        got = await rig_raw(state, action, params, timeout)
        if action in ("query_maa_types", "query_character"):
            got = {**got, "government": government, "government_type": government}
        return got
    monkeypatch.setattr(M, "_send_raw", told)
    rig.do("change_law", {"law": law})
    assert "change_realm_law" not in rig.writes()


@pytest.mark.parametrize("government,law,sent", [("feudal_government", "partition_succession_law", True),
                                                 ("clan_government", "single_heir_succession_law", True),
                                                 ("clan_government", "partition_succession_law", False),
                                                 (None, "partition_succession_law", False)])
def test_a_law_on_the_rulers_own_list_is_sent(monkeypatch, government, law, sent):
    rig, raw = Rig(monkeypatch), M._send_raw

    async def told(state, action, params, timeout=0):
        got = await raw(state, action, params, timeout)
        return {**got, "government": government} if action == "query_maa_types" else got
    monkeypatch.setattr(M, "_send_raw", told)
    rig.do("change_law", {"law": law})
    assert ("change_realm_law" in rig.writes()) is sent


@needs_game
def test_the_list_holds_no_law_whose_window_hides_it():
    """Each law on a government's list: its `potential` does not name that government among those it leaves out."""
    import redesign as R
    flag = {"feudal_government": "government_is_feudal", "tribal_government": "government_is_tribal", "clan_government": "government_is_clan"}
    for gov, laws in R.REALM_SUCCESSION_LAWS.items():
        for law in laws:
            assert flag[gov] not in _law(law)["potential"], (gov, law)
