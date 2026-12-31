"""The money block reports what is real and says what is missing.

HOST ONLY. Pure shape over a reply; no bridge, no game.

The bridge sent four parts beside the monthly income as its breakdown (gross_domain, net_domain, total_expenses,
net_gold). They are the realm TREASURY's (the script's treasury_income, its variable part, its expenses, its new budget):
zero for every ruler without a treasury, and never his own income or expenses. They are gone from the reply.

  M1  gold and monthly_income (= income_breakdown.total_monthly) are reported, the income as before expenses
  M2  no breakdown of it, and no word of one
  M4  monthly_income is income_breakdown.total_monthly, never the merit
  M5  no income read: monthly_income None (unmeasured), never 0 or merit
  M6  `expenses` is None with a reason -- never 0, which would read as a realm
      with no costs
  M7  no fabricated arithmetic: the block contains no derived expense or margin
  The figures are query_character's (build_char_profile
      writes gold, merit and income_breakdown); query_realm writes none of
      them, and reading it there told every seat "monthly_income null". The doubles below
      serve the money on query_character and an emitter-shaped query_realm
      (query_handlers.cpp build_char_profile: r.key("gold"), r.key("merit"),
      r.key("income_breakdown") with total_monthly; do_query_realm: r.key("income") {monthly}).
"""
from __future__ import annotations

import asyncio
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import redesign as R                                             # noqa: E402

#: What the bridge sends, from a recorded reply.
INCOME = {"total_monthly": 15.47}


class _GW:
    def __init__(self, char):
        self._char = char

    async def read_many(self, specs):
        out = []
        for verb, _ in specs:
            if verb == "query_realm":
                out.append({"held_title_count": 1, "income": {"monthly": 99.0}})
            elif verb == "query_character":
                out.append({"age": 40, **self._char})
            else:
                out.append({})
        return out

    async def read(self, verb, params):
        return {}

    async def delta_records_since_last(self):
        return []

    def game(self):
        return {"speed": 2}

    @property
    def health(self):
        return {}


def _money(char):
    async def go():
        gw = _GW(char)
        oa, op = R._resolve_actor, R._dejure_pair

        async def actor(_g, cid, _t):
            return ({"id": cid or 1}, None)

        async def pair(_g, _c, keys, **kw):
            return [{"total": 1, "held": 1, "title_key": k} for k in keys]
        R._resolve_actor, R._dejure_pair = actor, pair
        try:
            env = await R.observe_impl(gw, character_id=1, depth="brief")
        finally:
            R._resolve_actor, R._dejure_pair = oa, op
        return ((env.get("result") or {}) if isinstance(env, dict) else {}).get("money")
    return asyncio.run(go())


class ObserveMoney(unittest.TestCase):

    def test_M1_gold_and_income_are_reported(self):
        m = _money({"gold": 87.75, "merit": 0.0,
                    "income_breakdown": dict(INCOME, total_monthly=4.2)})
        self.assertEqual(m["gold"], 87.75)
        self.assertEqual(m["monthly_income"], 4.2)
        self.assertIs(m["in_debt"], False)

    def test_M2_the_treasurys_figures_are_no_breakdown_of_his_income(self):
        """RED without the rule: breakdown None, "not read: every part came as zero, which means not filled in"."""
        m = _money({"gold": 10, "merit": 0.0, "income_breakdown": dict(INCOME)})
        self.assertFalse([k for k in m if k.startswith("breakdown")], m)
        self.assertIsNone(m["expenses"])
        self.assertIn("before expenses", m["unit"])

    def test_M4_monthly_income_is_total_monthly_never_the_merit(self):
        """RED without the rule: money.monthly_income read query_character's
        `monthly_income` (the merit stock, now emitted as `merit`), so on this
        emitter-shaped reply (merit 430, total_monthly 5.68) it read None."""
        m = _money({"gold": 10, "merit": 430.0,
                    "income_breakdown": dict(INCOME, total_monthly=5.68)})
        self.assertEqual(m["monthly_income"], 5.68)
        self.assertNotIn("totals_disagree", m)
        self.assertNotIn(430.0, [v for v in m.values() if isinstance(v, float)])

    def test_M5_no_breakdown_no_income(self):
        m = _money({"gold": 10, "merit": 12.0})
        self.assertIsNone(m["monthly_income"],
                          "no income_breakdown: unmeasured, never 0 and never the merit")

    def test_M6_expenses_is_None_with_a_reason_never_zero(self):
        m = _money({"gold": 10, "merit": 0.0})
        self.assertIsNone(m["expenses"])
        self.assertIsNot(m["expenses"], 0)
        self.assertIn("does not mean that nothing is spent",
                      m["expenses_absent"],
                      "the review required this sentence IN THE REPLY so a seat "
                      "cannot read the absence as zero spending")
        self.assertIn("Your gold is read each time", m["expenses_absent"])

    def test_M7_no_fabricated_arithmetic(self):
        m = _money({"gold": 87.75, "merit": 0.0,
                    "income_breakdown": dict(INCOME)})
        for forbidden in ("margin", "net_monthly", "surplus", "profit",
                          "expenses_estimated", "runway"):
            self.assertNotIn(forbidden, m,
                             f"{forbidden!r} would be a number nothing sourced")


class ObserveMoneyIsTheCharacters(unittest.TestCase):

    def test_M8_the_money_is_read_off_query_character(self):
        """RED without the rule: monthly_income None with it on the query_character reply."""
        m = _money({"gold": 204.0, "merit": 0.0, "income_breakdown": {"total_monthly": 6.5}})
        self.assertEqual((m["gold"], m["monthly_income"]), (204.0, 6.5))


if __name__ == "__main__":
    unittest.main()
