"""Compare the room catalogue (minimums, targets) with the ResPlan aggregates in app/domain/priors.json.

    python -m scripts.compare_priors                      # the bands 1bhk|all .. 4bhk+|all
    python -m scripts.compare_priors 2bhk|50-80 3bhk|>120  # chosen bands

Prints, per room type and band: our min / target area and min short side against the data's P10 / P50 / P90 and
flags a target that differs from the data's median by more than 20 %. Only targets are ever tuned from this;
the minimums are building-code style limits and do not change because of the data.
"""
from __future__ import annotations

import sys

sys.path.insert(0, ".")

from app.domain.catalog import CATALOG  # noqa: E402
from app.domain.priors import load_priors  # noqa: E402

FLAG = 0.20
# our room type(s) summed -> ResPlan class. ResPlan's "living" includes the dining space and the circulation.
ROWS = [
    ("bedroom", ("bedroom",)),
    ("bathroom", ("bathroom",)),
    ("kitchen", ("kitchen",)),
    ("living", ("living",)),
    ("living+dining+passage", ("living", "dining", "passage")),
]


def compare(bands: list[str]) -> list[dict]:
    doc = load_priors()
    out = []
    for key in bands:
        band = doc["bands"].get(key)
        if band is None:
            print(f"(no band {key})")
            continue
        for label, types in ROWS:
            data = band["rooms"].get(types[0] if types[0] != "living" else "living")
            if data is None:
                continue
            ours_target = sum(CATALOG[t].target_area_m2 for t in types)
            ours_min = sum(CATALOG[t].min_area_m2 for t in types)
            first = CATALOG[types[0]]
            p10, p50, p90 = data["area"]
            diff = (ours_target - p50) / p50
            out.append({
                "band": key, "n": band["n"], "room": label, "min": ours_min, "target": ours_target, "min_short": first.min_short_mm / 1000,
                "p10": p10, "p50": p50, "p90": p90, "short_p10": data["short"][0], "short_p50": data["short"][1],
                "diff": diff, "flag": abs(diff) > FLAG, "short_flag": first.min_short_mm / 1000 > data["short"][0] * (1 + FLAG)})
    return out


def main(argv: list[str]) -> None:
    bands = argv or [f"{b}|all" for b in ("1bhk", "2bhk", "3bhk", "4bhk+")]
    print(f"{'band':12} {'n':>5} {'room':22} {'min':>5} {'target':>6} | {'P10':>5} {'P50':>5} {'P90':>5} | {'min short':>9} {'short P10':>9} {'P50':>5} | target vs P50")
    for r in compare(bands):
        flag = "  <-- differs > 20 %" if r["flag"] else ""
        print(f"{r['band']:12} {r['n']:5d} {r['room']:22} {r['min']:5.1f} {r['target']:6.1f} | {r['p10']:5.1f} {r['p50']:5.1f} {r['p90']:5.1f} | "
              f"{r['min_short']:9.2f} {r['short_p10']:9.2f} {r['short_p50']:5.2f} | {r['diff'] * 100:+5.0f} %{flag}")


if __name__ == "__main__":
    main(sys.argv[1:])
