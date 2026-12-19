"""Read golden files and print, as Markdown, what each entry point starts the engine with and (with --against) what changed between two sets of golden files.

  python -m tests.snapshot.report                          (the golden files of this tree)
  python -m tests.snapshot.report --golden A --against B   (A = this tree's, B = another tree's, e.g. the branch f-0213-df2ux)
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

from .matrix import ENTRY_POINTS, MACHINES, MODEL_SETS

GOLDEN = Path(__file__).resolve().parent / "golden"


def load(root: Path):
    out = {}
    for m in MACHINES:
        for s in MODEL_SETS:
            p = root / m.key / f"{s.key}.json"
            if p.is_file():
                out[(m.key, s.key)] = json.loads(p.read_text(encoding="utf-8"))["entries"]
    return out


def drafter(rec) -> str:
    eng = rec.get("engine")
    if not eng:
        return "not driven" if rec.get("not_driven") else "?"
    a = eng["argv"]
    if "--dspark" in a:
        return "DSpark " + a[a.index("--dspark") + 1]
    if "--draft" in a:
        pack = a[a.index("--draft-model") + 1]
        return "DFlash2 %s conf %s spec %s" % ("tuned" if "strata1" in pack else "stock", a[a.index("--draft-conf") + 1], a[a.index("--spec") + 1])
    return "MTP" if "--mtp" in a else "none"


def table(data) -> list[str]:
    lines = ["| machine class | set | Terminal launch |", "|---|---|---|"]
    for m in MACHINES:
        for s in MODEL_SETS:
            e = data.get((m.key, s.key))
            if e:
                lines.append(f"| {m.key} | {s.key} | {drafter(e['launch'])} |")
    return lines


def changed(a, b) -> list[str]:
    cnt = collections.defaultdict(list)
    for key in sorted(a):
        for entry in ENTRY_POINTS:
            ra, rb = a[key].get(entry), (b.get(key) or {}).get(entry)
            if ra != rb:
                parts = sorted(k for k in set(ra or {}) | set(rb or {}) if (ra or {}).get(k) != (rb or {}).get(k))
                cnt[(entry, tuple(parts))].append("%s/%s" % key)
    lines = ["| entry | what changed | cells |", "|---|---|---|"]
    for (entry, parts), cells in sorted(cnt.items()):
        lines.append(f"| {entry} | {', '.join(parts)} | {len(cells)}: {', '.join(cells[:4])}{' ...' if len(cells) > 4 else ''} |")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(GOLDEN))
    ap.add_argument("--against")
    a = ap.parse_args(argv)
    data = load(Path(a.golden))
    print("## Drafter each entry point starts the engine with\n")
    print("\n".join(table(data)) + "\n")
    if a.against:
        other = load(Path(a.against))
        print("## Changes between the two sets of golden files\n")
        print("\n".join(changed(data, other)) + "\n")
        print("## The other set's drafter table\n")
        print("\n".join(table(other)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
