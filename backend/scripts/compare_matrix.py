"""Compare two scenario_matrix stdout logs: outcome changes (works -> other first), total seconds and the briefs that
slowed most, Vastu yardstick changes.

    python -m scripts.compare_matrix old.log new.log
"""
from __future__ import annotations

import re
import sys

LINE = re.compile(r"\S+\s+(\w+)\s+exp=\w+\s+([\d.]+)s\s+opts=(\d+)\s+(.*?)\s{2}\|\s(.*)")
YARD = re.compile(r"vastu yardstick (\d+)")


def parse(path: str) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for line in open(path, encoding="utf-8", errors="replace"):
        m = LINE.match(line.strip())
        if not m:
            continue
        outcome, secs, opts, name, notes = m.groups()
        key, k = name.strip(), 2
        while key in rows:  # duplicate names keep their order
            key, k = f"{name.strip()} #{k}", k + 1
        y = YARD.search(notes)
        rows[key] = {"outcome": outcome, "seconds": float(secs), "options": int(opts),
                     "yardstick": int(y.group(1)) if y else None}
    return rows


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    old, new = parse(sys.argv[1]), parse(sys.argv[2])
    common = [k for k in old if k in new]
    print(f"old: {len(old)} scenarios, new: {len(new)} scenarios, common: {len(common)}")
    for k in old:
        if k not in new:
            print(f"  only in old: {k}")
    for k in new:
        if k not in old:
            print(f"  only in new: {k}")

    changes = [(k, old[k]["outcome"], new[k]["outcome"]) for k in common if old[k]["outcome"] != new[k]["outcome"]]
    regress = [c for c in changes if c[1] == "works"]
    print(f"\nOutcome changes: {len(changes)}  (regressions works -> other: {len(regress)})")
    for k, a, b in regress + [c for c in changes if c not in regress]:
        print(f"  {'REGRESSION' if a == 'works' else 'changed':10s} {a} -> {b}  {k}")

    t_old = sum(old[k]["seconds"] for k in common)
    t_new = sum(new[k]["seconds"] for k in common)
    ratio = f"{t_new / t_old:.2f}x" if t_old else "n/a"
    print(f"\nTotal seconds (common scenarios): old {t_old:.0f}, new {t_new:.0f}  ({ratio})")
    print("Slowed most:")
    for k in sorted(common, key=lambda k: old[k]["seconds"] - new[k]["seconds"])[:8]:
        print(f"  {new[k]['seconds'] - old[k]['seconds']:+7.1f}s  {old[k]['seconds']:.1f} -> {new[k]['seconds']:.1f}  {k}")

    both = [k for k in common if old[k]["yardstick"] is not None and new[k]["yardstick"] is not None]
    diffs = sorted(((new[k]["yardstick"] - old[k]["yardstick"], k) for k in both))
    if both:
        mo = sum(old[k]["yardstick"] for k in both) / len(both)
        mn = sum(new[k]["yardstick"] for k in both) / len(both)
        print(f"\nVastu yardstick ({len(both)} scenarios): mean {mo:.1f} -> {mn:.1f}  ({mn - mo:+.1f})")
        print("Worst 6:")
        for d, k in diffs[:6]:
            print(f"  {d:+4d}  {old[k]['yardstick']} -> {new[k]['yardstick']}  {k}")
        print("Best 6:")
        for d, k in diffs[::-1][:6]:
            print(f"  {d:+4d}  {old[k]['yardstick']} -> {new[k]['yardstick']}  {k}")


if __name__ == "__main__":
    main()
