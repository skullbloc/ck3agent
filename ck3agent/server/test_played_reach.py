"""Which acts the bridge can have the game judge as a played ruler's (played_reach.py): the reading on a small script of our own,
then the lists of ai_terms.py found again in the game's files."""
from collections import Counter

import pytest

import ai_terms as A
import faction_letters as F
import played_reach as P
import reopened
import seat_events as S
from test_ai_terms import needs_game

SCRIPT = {
    "common/scripted_effects/a.txt": """
        asks_effect = { if = { limit = { is_ai = yes } add_gold = 1 } }
        plain_effect = { add_gold = 1 }
        begins_effect = { start_scheme = { type = $SCHEME_TYPE$ $TARGET_TYPE$ = root } }
        moves_effect = { set_player_character = scope:x }""",
    "common/on_action/a.txt": "asking_action = { effect = { asks_effect = yes } } late_list = { events = { delay = { days = 3 } e.2 } }",
    "common/story_cycles/a.txt": "story_asks = { on_setup = { asks_effect = yes } } story_plain = { on_setup = { add_gold = 1 } }",
    "common/schemes/scheme_types/a.txt": "learn = { on_ready = { is_ai = yes } } idle = { on_ready = { add_gold = 1 } }",
    "common/character_interactions/a.txt": "tells_a_story = { on_accept = { create_story = { type = story_asks } } }",
    "common/activities/activity_types/a.txt": "quiet_feast = { on_start = { add_gold = 1 } }",
    "common/task_contracts/a.txt": "asks_at_its_end = { on_completed = { asks_effect = yes } } plain_contract = { on_completed = { add_gold = 1 } }",
    "events/a.txt": """
        e.1 = { immediate = { asks_effect = yes } }
        e.2 = { option = { trigger_event = e.1 } }
        e.3 = { option = { trigger_event = { id = e.1 days = 5 } } }
        e.4 = { option = { plain_effect = yes ai_chance = { base = 1 modifier = { is_ai = yes } } } }""",
}


@pytest.fixture(autouse=True)
def acts_open(monkeypatch):
    monkeypatch.setenv(reopened.ENV[reopened.ACTS], "1")


@pytest.fixture
def small(tmp_path):
    for rel, text in SCRIPT.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    return P.Reach(tmp_path, F.parse)


@pytest.mark.parametrize("effect,when", [
    ("plain_effect = yes", ""), ("trigger_event = e.4", ""), ("start_story_x = yes create_story = story_plain", ""),
    ("is_ai = yes", "now"), ("asks_effect = yes", "now"), ("trigger_event = e.2", "now"),
    ("trigger_event = { on_action = asking_action }", "now"),
    ("trigger_event = { id = e.1 days = 5 }", "chain"), ("trigger_event = { id = e.2 months = { 1 2 } }", "chain"),
    ("trigger_event = e.3", "chain"), ("trigger_event = { on_action = late_list }", "chain"),
    ("asks_effect = yes trigger_event = { id = e.1 days = 5 }", "now chain"),
    ("trigger_event = { on_action = asking_action days = 5 }", "lost"),
    ("create_story = story_asks", "lost"), ("start_scheme = { type = learn target_character = root }", "lost"),
    ("moves_effect = yes", "lost"), ("run_interaction = { interaction = tells_a_story actor = root }", "lost"),
    ("begins_effect = { SCHEME_TYPE = learn TARGET_TYPE = target_character }", "lost"),
    ("begins_effect = { SCHEME_TYPE = idle TARGET_TYPE = target_character }", ""),
    ("start_travel_plan = { destination = root.capital_province on_arrival_event = e.1 }", "lost"),
    ("start_travel_plan = { destination = root.capital_province on_arrival_on_action = asking_action return_trip = yes }", "lost"),
    ("start_travel_plan = { destination = root.capital_province on_arrival_event = e.4 }", ""),
    ("create_task_contract = { task_contract_type = asks_at_its_end location = root.location }", "lost"),
    ("create_task_contract = { task_contract_type = plain_contract location = root.location }", ""),
    ("ai_attempt_to_host_activity = quiet_feast has_story = story_asks", ""),
])
def test_when_a_script_asks(small, effect, when):
    assert small.when(F.parse(effect)) == frozenset(when.split())


def test_one_choice_of_a_list_is_read_without_the_others():
    tree = F.parse("""show_as_tooltip = { if = { limit = { scope:one = yes } first = yes }
                      else_if = { limit = { scope:two = yes } second = yes } } always = yes""")
    assert "second" not in str(P.branch(tree, "one")) and "first" in str(P.branch(tree, "one"))
    assert "always" in str(P.branch(tree, "none")) and "first" not in str(P.branch(tree, "none"))


def _decisions():
    root = S.game_dir()
    return {k: v for p in sorted((root / "common/decisions").rglob("*.txt"))
            for k, v in F.parse(p.read_text(encoding="utf-8-sig", errors="replace")) if isinstance(v, list)}


@needs_game
def test_the_lists_are_what_the_files_say():
    reach, found = F.reach(S.game_dir()), _decisions()
    first, later, closed = set(), set(), set()
    for name in A.PLAYED_DECISIONS | A.LATER_DECISIONS | A.STAY_CLOSED_DECISIONS:
        when = reach.when(found[name])
        for_ai = any(("is_ai", "yes") in v for k, v in found[name] if k in ("is_shown", "is_valid") and isinstance(v, list))
        assert when or for_ai, name
        (closed if for_ai or P.LOST in when else later if P.CHAIN in when else first).add(name)
    # this one by the choice taken: two of them start a scheme, the others do not
    choices = [dict(v)["value"] for k, v in dict(found["recruit_court_position_decision"])["widget"] if k == "item"]
    effect = dict(found["recruit_court_position_decision"])["effect"]
    lost = {c for c in choices if P.LOST in reach.when(P.branch(effect, c))}
    assert lost == A.CLOSED_CHOICES["recruit_court_position_decision"] and len(choices) == 14
    assert P.CHAIN in reach.when(P.branch(effect, "hire_physician_decision"))
    closed.discard("recruit_court_position_decision")
    later.add("recruit_court_position_decision")
    assert (first, later, closed) == (A.PLAYED_DECISIONS, A.LATER_DECISIONS, A.STAY_CLOSED_DECISIONS)
    assert (len(first), len(later), len(closed)) == (158, 36, 79)


@needs_game
def test_the_five_ways_to_lose_stress_are_open_again():
    assert {f"stress_loss_{w}_decision" for w in ("irritable", "reclusive")} <= A.PLAYED_DECISIONS
    assert {f"stress_loss_{w}_decision" for w in ("athletic", "rakish", "flagellant")} <= A.LATER_DECISIONS


@needs_game
@pytest.mark.parametrize("event,option,needs", [("chariot_race_ongoing_jp.0100", 0, "played"), ("chariot_race.0100", 0, "later")])
def test_a_rule_on_an_event_says_what_it_needs(event, option, needs):
    rule = {"event": event, "answer": "option", "option_index": option}
    assert S.shut_rule(rule) is None and rule["needs"] == needs


@needs_game
def test_every_option_of_the_games_events(monkeypatch):
    """How many the bridge can and cannot have carried out as a played ruler's."""
    root, options = S.game_dir(), []
    for p in sorted((root / "events").rglob("*.txt")):
        for event, body in F._parsed(p):
            if isinstance(body, list):
                monkeypatch.setitem(S._EVENT_CACHE, event, (True, str(p.relative_to(root))))
                options += [(event, i) for i in range(sum(k == "option" and isinstance(v, list) for k, v in body))]
    said = Counter(why or f"open {needs}" for why, needs in (F.window_terms(e, i) for e, i in options))
    assert (said["open "], said["open played"], said["open later"], len(options)) == (18016, 1942, 1133, 24526)
    assert said[F._twins.SAME_WORDS] > 0          # an event another shares its words with is refused before any of this
    asked_before = next(n for w, n in said.items() if w.startswith("the event asked who runs its ruler"))
    not_followed = next(n for w, n in said.items() if w.startswith("what it does can differ"))
    assert (asked_before, not_followed) == (1574, 893)
