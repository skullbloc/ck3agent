#!/usr/bin/env python3
"""Write the casus belli price rows of the bridge from the game's own files.

    python3 scripts/gen_cb_prices.py --game <install>/game            # writes bridge/include/cb_prices_<version>.inc
    python3 scripts/gen_cb_prices.py --game <install>/game --check    # exit 1 when the file differs from what it would write

A row holds none of the game's text: the casus belli, the file it stands in, and the SHA-256 of its prestige and its piety value
(comments out, white space folded, one line each). The bridge reads the text itself from the player's files and compares. The
last field says whether a value, or a script value or trigger it names, reads the war's titles or its claimant.
"""
import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ck3agent" / "server"))
import game_facts  # noqa: E402

PRICES = """county_struggle_cb fp2_border_raid claim_cb county_conquest_cb duchy_conquest_cb ducal_conquest_cb
individual_county_de_jure_cb individual_duchy_de_jure_cb vassalization_cb make_tributary_cb tribal_subjugation_cb
minor_religious_war religious_war major_religious_war independence_war tributary_independence_war""".split()
PLAYED = """fp1_varangian_adventurer_conquest legendary_adventure imperial_expedition_cb reclaim_relic_artifact_war
ep3_laamp_adventurer_county_invasion ep3_laamp_adventurer_duchy_invasion ep3_laamp_adventurer_kingdom_invasion
ep3_laamp_adventurer_empire_invasion""".split()
#: every price names this one, for a struggle's discount: a price is read without the war's title all the same
NOT_FOLLOWED = {"is_struggle_parameter_active_variable_cb_target_secondary_county_trigger"}
WAR_TITLES = re.compile(r"\btarget_titles\b|\bscope:claimant\b")


def block(text: str, i: int) -> str:
    depth = 0
    for j in range(i, len(text)):
        depth += {"{": 1, "}": -1}.get(text[j], 0)
        if depth == 0:
            return text[i:j + 1]
    raise ValueError("a block that does not close")


def entries(folder: Path) -> dict:
    """{name: value} of every entry at the top of the folder's files; a later file's wins, as in the game."""
    out: dict = {}
    for f in sorted(folder.glob("*.txt")):
        text = re.sub(r"#.*", "", f.read_text(encoding="utf-8-sig"))
        i = 0
        while m := re.compile(r"([\w.:@]+)\s*=\s*").search(text, i):
            v = block(text, m.end()) if text[m.end():m.end() + 1] == "{" else re.match(r"\S*", text[m.end():])[0]
            out[m[1]] = " ".join(v.split())
            i = m.end() + max(1, len(v))
    return out


def rows_of(game: Path, keys: list) -> dict:
    """{casus belli: (file name, prestige value, piety value)}."""
    folder = game / "common/casus_belli_types"
    cbs, home = entries(folder), {}
    for f in sorted(folder.glob("*.txt")):
        text = re.sub(r"#.*", "", f.read_text(encoding="utf-8-sig"))
        home.update({cb: f.name for cb in keys if re.search(rf"(?m)^{cb}\s*=", text)})
    out = {}
    for cb in keys:
        cost = field(cbs[cb], "cost")
        if gold := field(cost, "gold"):
            raise SystemExit(f"{cb} costs gold too ({gold}): the row has no place for it")
        out[cb] = (home[cb], field(cost, "prestige"), field(cost, "piety"))
    return out


def fingerprint(prestige: str, piety: str) -> str:
    return hashlib.sha256(f"{prestige}\n{piety}".encode()).hexdigest()


def field(body: str, key: str) -> str:
    """The value of `key` at the top of `body`, "" when it has none."""
    depth, i = 0, 0
    for m in re.finditer(r"[{}]|\b" + key + r" = ", body):
        if m[0] == "{":
            depth += 1
        elif m[0] == "}":
            depth -= 1
        elif depth == 1:
            rest = body[m.end():]
            return block(rest, 0) if rest[0] == "{" else rest.split(" ")[0]
    return ""


def reads_titles(value: str, names: dict, seen: set) -> bool:
    if WAR_TITLES.search(value):
        return True
    for w in set(re.findall(r"\w+", value)) & names.keys() - seen:
        seen.add(w)
        if reads_titles(names[w], names, seen):
            return True
    return False


def render(game: Path, version: str) -> str:
    names = {**entries(game / "common/script_values"), **entries(game / "common/scripted_triggers")}
    out = [f"// Written by scripts/gen_cb_prices.py from the files of CK3 {version}. Do not edit."]
    for table, keys in (("kCbPrices", PRICES), ("kPlayedCbPrices", PLAYED)):
        out.append(f"inline constexpr CbPrice {table}[] = {{")
        for cb, (home, p, q) in rows_of(game, keys).items():
            titles = reads_titles(p + " " + q, names, set(NOT_FOLLOWED))
            out.append(f'    {{"{cb}", "{home}", "{fingerprint(p, q)}", {str(titles).lower()}}},')
        out.append("};")
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--game", required=True, type=Path)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    version = game_facts.version_of(a.game)
    if not version:
        raise SystemExit(f"{a.game} does not say its version")
    target = ROOT / "bridge/include" / f"cb_prices_{version.replace('.', '_')}.inc"
    text = render(a.game, version)
    if a.check:
        same = target.is_file() and target.read_text() == text
        print(f"{target.name}: {'same' if same else 'DIFFERS from the files'}")
        return 0 if same else 1
    target.write_text(text)
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
