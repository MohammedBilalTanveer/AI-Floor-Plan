import sys, json, time, logging
sys.path.insert(0, '.')
logging.disable(logging.CRITICAL)
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings

PROG = {
 "1bhk": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "is_master": True, "attached_bathroom": True},
          {"type": "pooja"}],
 "2bhk": [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
          {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"},
          {"type": "pooja"}],
 "3bhk": [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
          {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom", "count": 2},
          {"type": "bathroom"}, {"type": "pooja"}, {"type": "utility"}],
}
w, d, facing, roads, prog = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4].split(","), sys.argv[5]
v = validate_requirements(RequirementsInput.model_validate({
    "plot": {"width": w, "length": d, "unit": "ft", "facing": facing, "road_sides": roads},
    "building": {"floors": 1, "house_type": "independent", "parking": False, "parking_required": False, "lift": False},
    "floors": [{"level": 0, "rooms": PROG[prog]}],
    "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority", "vastu_strength": "balanced"},
    "confirmed_assumptions": ["provisional_footprint"]}))
case = f"{w}x{d}-{facing}-{'+'.join(roads)}-{prog}"
if v.status != "ok":
    print(json.dumps({"case": case, "status": v.status})); sys.exit()
t = time.time()
out = LayoutGenerator(v.normalized, settings()).run()
el = time.time() - t
if not out.candidates:
    print(json.dumps({"case": case, "t": round(el, 1), "status": "no_plan"})); sys.exit()
c = out.candidates[0]
e = c.vastu.anchors.entrance
fp = c.plan.plot.footprint
door = next((o for f in c.plan.floors if f.level == 0 for o in f.openings if o.kind == "main_door"), None)
gen = {o.rule_id: (o.outcome, o.actual_zone) for o in c.vastu.outcomes}
print(json.dumps({"case": case, "t": round(el, 1), "status": "ok", "valid": c.validation.valid, "vastu": c.vastu.score,
                  "total": c.score.total, "side": e.boundary_side, "point": e.point_mm, "door_w": door.width if door else None,
                  "fp": [fp.x, fp.y, fp.w, fp.h], "ent_status": e.status, "zone": e.actual_zone,
                  "rooms": {a.anchor: [a.status, a.dominant_zone] for a in c.vastu.anchors.rooms},
                  "pooja": gen.get("V-POOJA"), "ent_rule": gen.get("V-ENTRANCE"), "met": c.vastu.anchors.met,
                  "label": c.vastu.anchors.label, "valid_all": all(x.validation.valid for x in out.candidates),
                  "n": len(out.candidates), "road_side": c.plan.plot.road_side}))
