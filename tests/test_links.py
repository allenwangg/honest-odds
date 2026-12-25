#!/usr/bin/env python3
"""Every relative link in the Markdown files, and every link from index.html into this
repository, points at something that exists. No network, no keys."""
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent


def anchors(path):
    heads = re.findall(r"^#+ (.*)$", path.read_text(), re.M)
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in heads}


n = 0
for page in ROOT.rglob("*.md"):
    if {".venv", "node_modules"} & set(page.relative_to(ROOT).parts):
        continue
    for target in re.findall(r"\]\(([^)\s]+)\)", page.read_text()):
        if re.match(r"[a-z]+:", target):
            continue
        name, _, section = target.partition("#")
        dest = (page.parent / name).resolve() if name else page
        assert dest.exists(), f"{page.relative_to(ROOT)} links to missing {target}"
        assert not section or dest.suffix != ".md" or section in anchors(dest), f"{page.relative_to(ROOT)}: {target}"
        n += 1

for link in re.findall(r'href="https://github\.com/allenwangg/([^"]+)"', (ROOT / "index.html").read_text()):
    repo, _, rest = link.partition("/")
    assert repo == "honest-odds", link
    path = re.sub(r"^(blob|tree)/master/", "", rest)
    assert (ROOT / path).exists(), link
    n += 1
print(f"{n} links resolve")
