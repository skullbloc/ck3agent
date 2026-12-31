"""The server's modules ship without our notes: a comment that cites one sends its reader to a file they do not have."""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
#: modules of the research tree that the public export leaves out
NOT_SHIPPED = {"agent.py", "cost_log.py", "decision_log.py", "personality_nudge.py"}
PRIVATE = re.compile(r"re/findings/|\bCLAUDE\.md\b|\bck-[a-z0-9]{4,5}\b")


def cited(text):
    return [f"{i}: {m[0]}" for i, line in enumerate(text.splitlines(), 1) if (m := PRIVATE.search(line))]


def test_no_shipped_module_cites_a_private_file():
    bad = {p.name: got for p in sorted(HERE.glob("*.py"))
           if not p.name.startswith("test_") and p.name not in NOT_SHIPPED and (got := cited(p.read_text(encoding="utf-8")))}
    assert not bad, bad


def test_CONTROL_a_citation_is_seen():
    assert cited("x\n# see re/findings/re_war.md") == ["2: re/findings/"] and cited("# as measured, bridge/include/x.h") == []
