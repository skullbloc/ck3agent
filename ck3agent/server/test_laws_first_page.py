"""Observe's first-page succession line, and where the law and heir reads land when observe is paged.

Fixtures: fixtures/law_line_reads_replies.json (Munster 1089, through test_law_line_reads.munster_gw: the reads
observe_impl really makes) and fixtures/observe_francia_over_cap.json (the largest recorded observe reply, 10.7 KB,
paged in two). The paged replies go through reply_fit.sent then reply_fit.delivered, as mcp_server.call_tool sends
them.

Controls: each row's `_control` runs the same check on what the code gave without the change (no line, the line's
input varied, PAGE_LATE or FIRST_LINES emptied) and asserts the check fails there. The control labelled
NON-DISCRIMINATING (no line at all) reds every line row alike, so it cannot tell one element from another; the
varied-input controls are the ones that do.
"""
import asyncio
import copy
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import law_line_reads as L  # noqa: E402
import redesign as R  # noqa: E402
import reply_fit as F  # noqa: E402
import test_law_line_reads as T  # noqa: E402
from succession_reads import VERDICT_RE  # noqa: E402

FRANCIA = json.loads((HERE / "fixtures" / "observe_francia_over_cap.json").read_text())["env"]


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.delenv(F.PAGES_ENV, raising=False)
    L.PREV_LINE.clear()
    F.reset_pages()
    yield
    L.PREV_LINE.clear()
    F.reset_pages()


def run(c):
    return asyncio.run(c)


def observe_env():
    return run(R.observe_impl(T.munster_gw(), character_id=T.MURCHAD))


def deliver(env):
    F.reset_pages()
    e = copy.deepcopy(env)
    return F.delivered(F.sent(e, "observe", {"depth": "brief"}), "observe", {"depth": "brief"})


def paths(o, pre=()):
    """Every leaf path of a page (a list as one leaf with its length)."""
    out = set()
    for k, v in o.items():
        if k == "more" and not pre:
            continue
        if isinstance(v, dict) and v:
            out |= paths(v, pre + (k,))
        else:
            out.add(".".join(pre + (k,)) + (f"[{len(v)}]" if isinstance(v, list) else ""))
    return out


def with_reads(env, reads_env):
    """`env` with reads_env's law and heir reads in its succession block, and its line (None: no line)."""
    e = copy.deepcopy(env)
    sb = reads_env["result"]["succession"]
    e["result"]["succession"] = {**e["result"]["succession"], "laws": sb["laws"],
                                 "heirs_two_deep": sb["heirs_two_deep"]}
    if reads_env["result"].get("succession_line"):
        e["result"]["succession_line"] = reads_env["result"]["succession_line"]
    return e


def realm(level=0, max_level=3, law="confederate_partition_succession_law"):
    return {"realm": {"succession_law": law, "gender_law": "male_preference_law",
                      "crown_authority": {"law": f"crown_authority_{level}", "level": level, "max_level": max_level}},
            "next_succession_under": {law: {"partition": True, "takers": [1, 2, 3], "intact": False}}}


def heirs(age=30, hh_age=7, hid=5, name="Brian"):
    hh = ({"id": 9, "age": hh_age, "child_if_heir_succeeded_today": hh_age < 16} if hh_age is not None
          else "none: the heir has no living child the realm's gender law admits")
    return {"ruler_age": 60, "heir": {"id": hid, "name": name, "age": age}, "heir_of_heir": hh}


def line(laws=None, hd=None, prev=None, date="1089.01.16"):
    return L.first_page_line(realm() if laws is None else laws, heirs() if hd is None else hd, prev, date)[0]


# ── job 1: the reads in the real path ────────────────────────────────────────────────

def test_observe_carries_the_laws_and_heirs_two_deep_through_the_pages():
    env = observe_env()
    out = deliver(env)
    pages = [out["result"]] + [p["result"] for p in F._STORES.get("observe", {}).get("pages", [])]
    on = {k: next((i + 1 for i, p in enumerate(pages) if k in (p.get("succession") or {})), None)
          for k in ("laws", "heirs_two_deep")}
    assert on["laws"] is not None and on["heirs_two_deep"] is not None, on


def test_observe_carries_the_reads_control():
    """Control: the same page walk on a reply without the reads (the recorded West Francia reply) finds neither."""
    F.reset_pages()
    out = F.delivered(copy.deepcopy(FRANCIA), "observe", {"depth": "brief"})
    pages = [out["result"]] + [p["result"] for p in F._STORES["observe"]["pages"]]
    assert not any("laws" in (p.get("succession") or {}) for p in pages)


def test_inspect_laws_delivers_succession_and_crown_whole():
    env = run(R.inspect_impl(T.munster_gw(), "laws", character_id=T.MURCHAD))
    out = F.delivered(F.sent(env, "inspect", {"subject": "laws"}), "inspect", {"subject": "laws"})
    sc = out["result"]["succession_and_crown"]
    assert {"realm", "changes", "next_succession_under", "heirs_two_deep"} <= set(sc)
    assert "truncated" not in out["result"] and F.size(out) <= F.CAP


def test_succession_core_stays_on_page_one_when_the_reads_go_later():
    """The recorded West Francia reply with the reads added: the succession block's own parts stay on page one, the
    two reads go after every other block; page one holds what it held without them."""
    base = deliver(FRANCIA)["result"]
    comp = deliver(with_reads(FRANCIA, {"result": {"succession": observe_env()["result"]["succession"]}}))["result"]
    assert paths(comp) == paths(base)
    assert comp["succession"]["outcome"] == "splits"


def test_succession_core_stays_on_page_one_control(monkeypatch):
    """Control: with PAGE_LATE emptied the whole succession block goes to page 2 (a seat then sees no succession on its first page)."""
    monkeypatch.setattr(F, "PAGE_LATE", {})
    comp = deliver(with_reads(FRANCIA, {"result": {"succession": observe_env()["result"]["succession"]}}))["result"]
    assert "succession" not in comp
    assert "succession: whole" in comp["more"]["on_later_pages"]["2"]


# ── job 2: the line's elements ───────────────────────────────────────────────────────

def test_line_names_the_law_and_the_crown_authority_of_its_max():
    s = line()
    assert "law confederate_partition_succession_law" in s and "crown authority 0 of 3" in s


def test_line_law_and_authority_control():
    s = line(realm(level=2, max_level=4, law="single_heir_succession_law"))
    assert "law single_heir_succession_law" in s and "crown authority 2 of 4" in s
    assert "crown authority 0 of 3" not in s


def test_line_names_the_heirs_age_and_whether_the_heirs_heir_is_a_child():
    s = line()
    assert "heir Brian age 30" in s and "heir's heir age 7, a child if the heir succeeded today" in s


def test_line_heir_control():
    s = line(hd=heirs(age=41, hh_age=20))
    assert "heir Brian age 41" in s and "heir's heir age 20, adult if the heir succeeded today" in s
    assert "a child" not in s
    assert "heir's heir none read (no living child of his the law admits)" in line(hd=heirs(hh_age=None))


def test_line_names_the_takers_under_partition():
    assert "partition: 3 takers" in line()


def test_line_names_one_taker_in_the_singular():
    one = {**realm(), "next_succession_under": {"confederate_partition_succession_law":
                                                {"partition": True, "takers": [1], "intact": True}}}
    s = line(laws=one)
    assert "partition: 1 taker;" in s or "partition: 1 taker." in s
    assert "1 takers" not in s


def test_line_takers_control():
    """Control: under a law that does not partition, no takers are named."""
    assert "partition" not in line(realm(law="single_heir_succession_law"))


def test_line_says_each_unread_in_words():
    s = line(laws={"realm": "unread: query_realm_laws returned no active_laws"},
             hd={"ruler_age": "unread", "heir": "unread: no primary heir read"})
    assert "law unread" in s and "crown authority unread" in s and "heir unread" in s
    s2 = line(hd={**heirs(), "heir_of_heir": "unread: the heir's children were not read"})
    assert "heir's heir unread" in s2
    s3 = line(laws={**realm(), "next_succession_under": {}})
    assert "partition: takers unread" in s3


def test_line_unread_control():
    """Control: a read in full names no `unread`."""
    assert "unread" not in line()


def test_line_trend_first_read_then_no_change():
    first, st = L.first_page_line(realm(), heirs(), None, "1089.01.16")
    assert "No earlier read to compare" in first
    again = L.first_page_line(realm(), heirs(), st, "1089.02.16")[0]
    assert "Since 1089.01.16: no change" in again


def test_line_trend_names_each_change():
    _, st = L.first_page_line(realm(level=1), heirs(), None, "1089.01.16")
    up = L.first_page_line(realm(level=2), heirs(), st, "1090.01.16")[0]
    assert "authority up from 1" in up
    down = L.first_page_line(realm(level=0), heirs(), st, "1090.01.16")[0]
    assert "authority down from 1" in down
    law = L.first_page_line(realm(level=1, law="partition_succession_law"), heirs(), st, "1090.01.16")[0]
    assert "law was confederate_partition_succession_law" in law
    heir = L.first_page_line(realm(level=1), heirs(hid=6, name="Donnchad"), st, "1090.01.16")[0]
    assert "heir was Brian" in heir


def test_line_trend_control():
    """Control: the same reads twice name no change (the trend rows above are not on regardless)."""
    _, st = L.first_page_line(realm(level=1), heirs(), None, "1089.01.16")
    s = L.first_page_line(realm(level=1), heirs(), st, "1090.01.16")[0]
    assert not any(x in s for x in ("authority up", "authority down", "law was", "heir was"))


def test_line_ends_with_the_full_read_and_holds_no_advice():
    s = line()
    assert s.endswith('Full read: inspect(subject="laws")')
    assert not VERDICT_RE.search(s)
    assert len(s.encode()) <= 320


def test_observe_carries_the_line_and_keeps_the_trend_per_ruler():
    first = observe_env()["result"]["succession_line"]
    assert first.startswith("Succession: law confederate_partition_succession_law; crown authority 0 of 3; heir ")
    assert "No earlier read to compare" in first
    again = observe_env()["result"]["succession_line"]
    assert "Since 1089.01.16: no change" in again


def test_observe_line_control_non_discriminating(monkeypatch):
    """NON-DISCRIMINATING control: without the line every line row reds alike (here: no key at all)."""
    monkeypatch.setattr(L, "line_for", lambda *a, **k: None)
    res = observe_env()["result"]
    assert res.get("succession_line") is None


# ── the pages ────────────────────────────────────────────────────────────────────────

def test_line_stays_on_page_one_of_the_largest_recorded_reply_and_moves_nothing():
    line_env = observe_env()
    base = deliver(FRANCIA)["result"]
    withl = with_reads(FRANCIA, line_env)
    out = deliver(withl)["result"]
    assert out["succession_line"] == line_env["result"]["succession_line"]
    assert paths(out) - {"succession_line"} == paths(base)
    assert F.size(deliver(withl)) <= F.CAP - F.wrapper_bytes("observe")


def test_line_moves_nothing_control(monkeypatch):
    """Control: with the line laid in the page's own room (FIRST_LINES emptied), page one loses a news block."""
    monkeypatch.setattr(F, "FIRST_LINES", {})
    base = deliver(FRANCIA)["result"]
    out = deliver(with_reads(FRANCIA, observe_env()))["result"]
    assert "succession_line" in out
    assert paths(base) - paths(out)
