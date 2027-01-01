"""A kept head is named alone, and a read that did not answer is not told as nobody, none or no."""
import pytest

import news
import threats
from test_ready_calls_asked import HIM, ME, Rig

KING = 50001


# ── a prisoner's head beside another execution ──────────────────────────────────────────────────────────────────────

def _executed(monkeypatch, options=None, wars=None, **who):
    rig = Rig(monkeypatch, {"query_character": lambda p: {"success": True, "id": int(p.get("character_id") or ME), "alive": True, "age": 40,
                                                          "faith_key": "catholic", "traits": [{"name": "brave"}], **who},
                            "get_active_wars": {"success": True, "wars": [], **(wars or {})}})
    rig.call("do", {"intent": "interact", "args": {"interaction": "execute_prisoner_interaction", "target_id": HIM,
                                                   **({"send_options": options} if options else {})}})
    return [p["send_options"] for a, p in rig.sent if a == "send_interaction"]


def test_control_one_other_way_is_refused_and_the_head_alone_is_sent(monkeypatch):
    assert _executed(monkeypatch, ["execution_public"], faith_key="tengri_pagan") == []
    assert _executed(monkeypatch, ["execution_beheaded"], faith_key="tengri_pagan") == ["execution_beheaded"]


@pytest.mark.parametrize("options", [["execution_beheaded", "execution_public"], "execution_beheaded,execution_devour"])
def test_the_head_named_first_does_not_open_another_way(monkeypatch, options):
    """The interaction is send_options_exclusive: the bridge selects each name in turn and the game keeps the last one."""
    assert _executed(monkeypatch, options, faith_key="tengri_pagan") == []


def test_wars_read_in_part_are_not_no_house_war(monkeypatch):
    """_convert_at_war_guard refuses the same reply; _execution_guard takes it as no such war."""
    assert _executed(monkeypatch, wars={"degraded": True, "fault_count": 1}) == []


# ── "higher_rank_neighbours: none" ─────────────────────────────────────────────────────────────────────────────────────────

GRAPH = f"# NODES\n@c_mine +d_a/k_a !{ME}\n@c_his +d_b/k_b !{KING}\n# EDGES\n@c_mine > c_his\n"


def _first_news(monkeypatch, silent=(), known=()):
    news.reset()
    threats.reset()

    def ch(p):
        who = int(p.get("character_id") or ME)
        return {"success": True, "id": who, "alive": True, "name": f"N{who}", "gold": 500.0, "age": 40, "house_id": 7, "has_realm": True,
                "liege_id": 0, "top_liege_id": who, "ruler_tier": 4 if who == KING else 3, "culture_id": 9, "military_strength": 900}
    replies = {
        "query_character": ch,
        "query_title_hierarchy": {"success": True, "held_titles": [{"title_id": 1, "key": "c_mine", "tier": 2}]},
        "query_realm": {"success": True, "realm_total_counties": 3, "military_strength": 900},
        "query_map_graph": {"success": True, "text": GRAPH},
        "query_claims": {"success": True, "claims": []},
        "get_active_wars": {"success": True, "wars": []},
        "query_innovation_progress": {"success": True, "innovations": [{"name": k, "is_known": True} for k in known]}}
    replies.update({a: {"success": False, "error": "timeout", "reason": "timeout"} for a in silent})
    said = Rig(monkeypatch, replies).call("observe", {"depth": "news"})
    return said["result"]["news"].get("higher_rank_neighbours"), said


def test_control_a_king_next_door_is_named(monkeypatch):
    row, _ = _first_news(monkeypatch)
    assert [a["id"] for a in row["attackers"]] == [KING], row


@pytest.mark.parametrize("silent", ["query_innovation_progress", "query_map_graph", "query_title_hierarchy", "query_realm"])
def test_no_vassalizer_is_not_said_when_nobody_could_tell(monkeypatch, silent):
    row, said = _first_news(monkeypatch, silent=(silent,))
    assert not row or row.get("attackers") != "none"


# ── an own read asked with no id (character_id 0) that did not answer ───────────────────────────────────────────────

def _own(monkeypatch, tool, args, silent):
    news.reset()
    threats.reset()
    replies = {
        "query_title_hierarchy": {"success": True, "held_titles": [{"title_id": 2, "key": "d_munster", "tier": 3}]},
        "query_realm": {"success": True, "realm_total_counties": 3, "primary_title_key": "d_munster"},
        "query_dejure_progress": {"success": True, "title_key": "d_munster", "held": 3, "total": 4, "fraction": 0.75},
        "query_realm_laws": {"success": True, "active_laws": [{"law_id": 1, "name": "crown_authority_1", "group_name": "crown_authority"}]},
        "query_available_law_changes": {"success": True, "groups": [{"group_name": "crown_authority", "current_law": "crown_authority_1",
                                                                     "options": [{"name": "crown_authority_2"}]}]}}
    if silent:
        replies[silent] = {"success": False, "error": "timeout", "reason": "timeout"}
    said = Rig(monkeypatch, replies).call(tool, args)
    return said["result"], [r for w in said["warnings"] for r in w.get("reads") or []]


def test_control_the_two_reads_are_told_when_they_answer(monkeypatch):
    assert _own(monkeypatch, "observe", {"depth": "brief"}, None)[0]["de_jure"]["primary_title"]["have"] == 3
    assert _own(monkeypatch, "inspect", {"subject": "laws"}, None)[0]["succession_and_crown"]["changes"]


def test_de_jure_counties_that_did_not_read_are_not_0_of_0(monkeypatch):
    out, unread = _own(monkeypatch, "observe", {"depth": "brief"}, "query_dejure_progress")
    row = out["de_jure"]["primary_title"]
    assert row["have"] is None or "query_dejure_progress" in unread, row


def test_law_changes_that_did_not_read_are_not_an_empty_list(monkeypatch):
    out, unread = _own(monkeypatch, "inspect", {"subject": "laws"}, "query_available_law_changes")
    assert out["succession_and_crown"]["changes"] != [] or "the laws you may change to" in unread, out["succession_and_crown"]


def test_a_host_order_nobody_answered_is_not_the_game_s_no(monkeypatch):
    rig = Rig(monkeypatch, {"script_action": {"success": False, "error": "timeout", "reason": "timeout"}})
    said = rig.call("do", {"intent": "host_activity", "args": {"activity": "feast"}})
    assert said["ok"] is False and said["result"]["guard"] == "unseen"
    assert "says no" not in said["blocked"]["summary"], said["blocked"]
