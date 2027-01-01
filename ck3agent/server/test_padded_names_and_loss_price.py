"""An open interaction's name with blanks after it is another interaction to the bridge; a lost war is never a gain of gold."""
import pytest

import ai_terms as A
import parity_reads as P
import redesign as R
from test_ai_terms import HIM, Rig

BLANK = {"s": " ", "n": "\n", "t": "\t"}
MADE = [("sway_interaction", "ttntstsstsssntttttnsssssss", "seduce_interaction"),
        ("sway_interaction", "snntsntnnsnttsnnsssnssssss", "befriend_interaction"),
        ("gift_interaction", "tnnsnntssnnssnssssssss", "grant_title_to_new_random_character_interaction")]
NAMES = [(o + "".join(BLANK[c] for c in pad), closed) for o, pad, closed in MADE]


@pytest.mark.parametrize("name,closed", NAMES)
def test_control_the_padded_name_is_the_closed_interactions_number(name, closed):
    assert closed not in P.OPEN_INTERACTIONS and name.strip() in P.OPEN_INTERACTIONS
    assert A.name_hash(name) == A.name_hash(closed)


def _numbers(rig):
    return {A.name_hash(p["interaction_type"]) for _, p in rig.sent if isinstance(p.get("interaction_type"), str)}


@pytest.mark.parametrize("name,closed", NAMES)
def test_control_the_closed_name_itself_is_not_sent(monkeypatch, name, closed):
    rig = Rig(monkeypatch)
    rig.do("interact", {"interaction": closed, "target_id": HIM})
    assert A.name_hash(closed) not in _numbers(rig)


@pytest.mark.parametrize("name,closed", NAMES)
def test_a_padded_name_is_not_sent_as_a_closed_interaction(monkeypatch, name, closed):
    rig = Rig(monkeypatch)
    rig.do("interact", {"interaction": name, "target_id": HIM})
    assert A.name_hash(closed) not in _numbers(rig)


def test_losing_a_war_is_never_told_as_a_gain_of_gold():
    assert R.loss_price("claim_cb")["gold"].startswith("a payment of gold")


@pytest.mark.parametrize("text", ["sway ", " sway", "a\tb", "a\n", ["x", "y "], {"k ": 1}])
def test_no_padded_text_passes_the_door(text):
    assert P.padded({"v": text}) and not P.padded({"v": "Ua Briain of Munster"})


@pytest.mark.parametrize("value,ok", [(5, True), ("5", True), (5.0, True), ("c_dublin", True), (None, True), ("", True), ("38660.0", False),
                                      ([5], False), (True, False), (5.5, False), ("five", False), (float("nan"), False), ({}, False)])
def test_an_id_that_cannot_be_read_stops_the_order(value, ok):
    assert (P.unreadable_id({"intent": "interact", "args": {"title_id": value}}) == "") is ok


def test_a_gift_with_an_unreadable_giver_is_not_sent_without_him(monkeypatch):
    rig = Rig(monkeypatch)
    rig.do("interact", {"interaction": "gift_interaction", "target_id": HIM, "secondary_actor_id": "38660.0"})
    assert not [a for a, _ in rig.sent if a == "send_interaction"]


def test_an_unread_law_group_is_not_none_in_force():
    import law_line_reads as L
    r = L.laws_now({"active_laws": [{"name": "partition_succession_law"}]})["realm"]
    assert all("unread" in str(r[k]) for k in ("succession_law", "gender_law", "crown_authority"))
