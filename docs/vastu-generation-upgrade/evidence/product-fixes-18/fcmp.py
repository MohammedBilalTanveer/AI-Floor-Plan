import json, sys
sys.path.insert(0, '/home/user/ai-floor-plan/backend')
from app.domain.geometry import Rect
from app.rules.vastu import load_profile, facing_pada
prof = load_profile("vastu-planwright-priority")
def load(p):
    return {r["case"]: r for r in map(json.loads, open(p))}
o, n = load(sys.argv[1]), load(sys.argv[2])
def cls(r):
    if r.get("status") != "ok" or not r.get("point"):
        return None
    fp = Rect(x=r["fp"][0], y=r["fp"][1], w=r["fp"][2], h=r["fp"][3])
    return facing_pada(prof, fp, *r["point"], r["side"])
print(f"{'case':34} {'old side/pada/cls':28} {'new side/pada/cls':28} {'K old>new':16} {'MB old>new':16} {'pooja':18} {'vastu':13} {'t':9}")
agg = {"old": {}, "new": {}}
for k in o:
    a, b = o[k], n.get(k, {})
    ca, cb = cls(a), cls(b)
    for tag, r, c in (("old", a, ca), ("new", b, cb)):
        g = agg[tag]
        g["n"] = g.get("n", 0) + 1
        if r.get("status") == "ok":
            g["ok"] = g.get("ok", 0) + 1
            g["valid"] = g.get("valid", 0) + bool(r["valid"] and r["valid_all"])
            if c: g[c[1]] = g.get(c[1], 0) + 1
            g["K"] = g.get("K", 0) + (r["rooms"].get("kitchen", ["", ""])[0] == "exact")
            g["MB"] = g.get("MB", 0) + (r["rooms"].get("master_bedroom", ["", ""])[0] == "exact")
            g["pooja"] = g.get("pooja", 0) + ((r.get("pooja") or [""])[0] == "met")
            g["vastu"] = g.get("vastu", 0) + r["vastu"]
            g["t"] = g.get("t", []) + [r["t"]]
    f = lambda r, c: (f"{r.get('side')}/{c[0]}/{c[1]}" if c else r.get("status"))
    rs = lambda r, x: (r.get("rooms", {}).get(x, ["-", "-"])[0][:5] + ":" + str(r.get("rooms", {}).get(x, ["-", "-"])[1]))
    print(f"{k:34} {f(a, ca):28} {f(b, cb):28} {rs(a,'kitchen'):>7}>{rs(b,'kitchen'):8} {rs(a,'master_bedroom'):>7}>{rs(b,'master_bedroom'):8}"
          f" {str((a.get('pooja') or ['-'])[0])[:6]}>{str((b.get('pooja') or ['-'])[0])[:6]:8} {a.get('vastu','-')}>{b.get('vastu','-')} {a.get('t','-')}>{b.get('t','-')}")
print()
import statistics as st
for tag, g in agg.items():
    ok = g.get("ok", 0)
    print(tag, {k: v for k, v in g.items() if k not in ("t", "vastu")}, "mean vastu", round(g["vastu"] / ok, 1),
          "median t", st.median(g["t"]), "max t", max(g["t"]))
