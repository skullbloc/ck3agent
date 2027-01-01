"""The release tarball carries docs/ without the rest of the repository, so a page there links beside itself or in full."""
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def test_no_page_links_out_of_docs():
    out = []
    for page in DOCS.rglob("*.md"):
        for target in re.findall(r"\]\(([^)\s]+)\)", page.read_text(encoding="utf-8")):
            path = target.split("#")[0]
            if path and not re.match(r"\w+:", path) and DOCS not in (page.parent / path).resolve().parents:
                out.append(f"{page.relative_to(DOCS)}: {target}")
    assert out == []
