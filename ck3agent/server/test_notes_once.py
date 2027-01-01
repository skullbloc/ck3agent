"""The notes set of the Munster task paid once (munster1066once): the Ireland set (ireland1066, the pool whole) with
the goal note in turn one.

The goal note states the task's reward in few words (counties, +10 once, play to the end date) and nothing of what
the title needs (the game's own requirements and price are read by formable_titles and inspect title); the set drops
the Ireland set's pad note (the pad note without its mint line comes in its place); turn one is the Ireland set's, the goal note where the pad note was. The set also drops the notes that
describe the Dublin start and are not true of Munster's ruler (NOT_MUNSTER: a culture change of Dublin's Norse land; prestige and purse figures read at Dublin). The limits are the served
set's: each note at most TEXT_MAX bytes, turn one at most TURN_ONE_MAX, the set at most SET_TOTAL_MAX. The
default set's version is pinned here (it is not this set's)."""
import json

import notes as N

SET = "munster1066once"
GOAL = "munster-once-goal"
#: the default set's notes scoped to the Dublin start , dropped from this set
NOT_MUNSTER = ("ai-converts-culture", "prestige-start-drain", "prestige-flow",
               )


def _doc():
    return N.load()


def test_the_set_is_served_within_every_limit():
    doc = _doc()
    assert N.problems(doc) == []
    d = N.derive(doc, SET)
    assert N.problems(d) == []
    assert N.set_bytes(d) <= N.SET_TOTAL_MAX
    assert len(json.dumps(N.turn_one_texts(d), ensure_ascii=False).encode()) <= N.TURN_ONE_MAX
    goal = next(n for n in d["notes"] if n["id"] == GOAL)
    assert len(goal["text"].encode()) <= N.TEXT_MAX and not N.PRIVATE_RE.search(json.dumps(goal))


def test_the_goal_note_states_the_reward():
    goal = next(n for n in N.derive(_doc(), SET)["notes"] if n["id"] == GOAL)["text"]
    # the reward in the words the prompt and the task's description use: the seat's ruler holds, both loss cases
    for words in ("+1/-1 per de jure Irish county won/lost", "+10 once", "when your ruler first holds k_ireland",
                  "(play on)", "-5 and the end if the line ends or passes to a ruler of another dynasty"):
        assert words in goal, words
    # the reward terms only: what the title needs is the game's own read (formable_titles, inspect title)
    assert "mint_title" not in goal and "duchies" not in goal


def test_turn_one_is_the_ireland_sets_with_the_goal_note_in_the_pad_notes_place():
    doc = _doc()
    want = [GOAL if x == "notes-pad-is-memory" else x for x in doc["sets"]["ireland1066"]["turn_one"]]
    assert doc["sets"][SET]["turn_one"] == want, "the Ireland turn one changed: re-take this set's from it"
    d = N.derive(doc, SET)
    ids = {n["id"] for n in d["notes"]}
    assert "notes-pad-is-memory" not in ids and {"notes-pad", GOAL} <= ids and not set(NOT_MUNSTER) & ids
    assert [n["id"] for n in d["notes"] if n["id"] not in ("notes-pad", GOAL)] == \
        [n["id"] for n in doc["notes"] if n["id"] not in ("notes-pad-is-memory", *NOT_MUNSTER)]
    # each dropped note is scoped to another 1066 seat, and none is in turn one
    by = {n["id"]: n for n in doc["notes"]}
    assert all("Dublin" in by[x]["scope"] and x not in want for x in NOT_MUNSTER)


def test_control_the_versions_are_pinned():
    doc = _doc()
    # each served figure checked against the game's files and scoped to its source: 618d4bbe488d (was cf8cfcaf887f);
    # the truce's other modifiers, the claim letter's struggle term before its floor, the crown-authority price by
    # realm size: e5842797c88a; the truce note scoped to most casus belli: b26b0c6df8b5; the goal note's mint line
    # removed and three general notes (a title's price beside the land, a weak heir, a demand's terms): 5e9919f4bc97
    # The invitations note lost the call that took a guest home: 13fdd9ff7bee
    # A duchy takes more than half its counties: ab8440bc30e0; what one start's games showed left five notes and the
    # note on claims and income went
    # the note on events: a rule set ahead is in general words alone: 8f74bc67fa9e (was 963d93cda5c3); each rule with its exceptions: 3cf0f419fcfc
    assert N.version(N.derive(doc, SET)) == "e197ea75757d"
    # the default set is general notes only (default_drop), its figures checked against the game's files:
    # f631a8a72e85 (was b92201c11c8e); the truce, claim letter and crown-authority wording: bce65ef7dcb5; the truce
    # note scoped to most casus belli: 440ecf864719; three general notes (a title's price beside the land, a weak
    # heir, a demand's terms): a856a156e2d6; the last advised moves went (create, not mint; act early; the perk path): was d73b4119121d
    # the note on events, as above: was 6a204ad47187
    # vows and disinheriting cost legitimacy too: were ba98b7a4e815 and 94b6161419be
    assert N.version(N.derive(doc, None)) == "88c7db92f561"
    assert N.version(N.derive(doc, SET)) != N.version(N.derive(doc, None))


# ── the set of the task whose seat names every length: without a rule only our own games had shown ──────────
ASKED, KIN = "munster1066asked", "no-fabrication-on-kin"


def test_the_later_set_is_this_one_without_the_note_on_a_parents_county():
    doc = _doc()
    own = {"ai-spends-for-you": "ai-spends-even-into-debt", "faction-demand-answered-by-ai": "faction-demand-answers",
           "demand-terms-vs-war": "demand-two-sides", "claim-war-prestige-price": "claim-war-costs-prestige",
           "kingdom-counts-vassals": "kingdom-counts-and-usurping", "raised-armies-block-declares": "raised-armies-block-war",
           "guest-activity-blocks-declares": "activity-blocks-war"}        # said anew here alone: older tasks keep their words
    old, new = N.derive(doc, SET), N.derive(doc, ASKED)
    assert N.problems(new) == [] and [own.get(x, x) for x in old["turn_one"]] == new["turn_one"]
    goal = "munster-once-goal"                 # its own words: what ends the episode, as it is judged
    assert [n for n in old["notes"] if n["id"] not in (KIN, goal, *own)] == \
        [n for n in new["notes"] if n["id"] not in (goal, *own.values())]
    said = {n["id"]: n["text"] for n in new["notes"]}
    assert set(own.values()) <= set(said) and not set(own) & set(said) and set(own) <= {n["id"] for n in old["notes"]}
    assert "every title" not in said["faction-demand-answers"] and "if lost" not in said["demand-two-sides"]
    assert "few decisions but those priced in gold" in said["ai-spends-even-into-debt"] and "debt" in said["ai-spends-even-into-debt"]
    assert not any(c.isdigit() for c in said["claim-war-costs-prestige"]) and "no call for that" in said["kingdom-counts-and-usurping"]
    assert not any("AI" in said[x] for x in ("raised-armies-block-war", "activity-blocks-war"))       # what the game's file says, and no more
    assert KIN in {n["id"] for n in old["notes"]} and KIN not in {n["id"] for n in new["notes"]}
    (g,) = [n["text"] for n in new["notes"] if n["id"] == goal]
    assert "at your ruler's death" in g and "titles pass" not in g
    assert "parent" not in json.dumps([N.render(n) for n in new["notes"]]).lower()
    assert "parent" in json.dumps([N.render(n) for n in old["notes"]]).lower()                  # the control: the older set keeps it
    assert N.version(new) not in (N.version(old), N.version(N.derive(doc, None)))


def test_the_default_notes_are_those_of_the_facts_version_and_the_played_sets_keep_their_words():
    import game_facts
    doc = _doc()
    now = doc["current"]
    assert now["game"] == game_facts.FACTS_FOR
    old, new = {n["id"]: n for n in doc["notes"]}, {n["id"]: n for n in now["notes"]}
    for name in (None, *now["sets"]):
        for n in N.derive(doc, name)["notes"]:
            assert not n["scope"].startswith("CK3 ") or n["scope"].startswith(f"CK3 {now['game']};")
            assert n["text"] == new.get(n["id"], old[n["id"]])["text"]
    for name in set(doc["sets"]) - set(now["sets"]):
        assert not [n for n in N.derive(doc, name)["notes"] if n in now["notes"]]
    assert N.problems(dict(doc, current=dict(now, sets=["nosuchset"]))) and N.problems(dict(doc, current=dict(now, game="")))
