import { describe, expect, it } from "vitest";
import apartment from "../fixtures/apartment.json";
import demo from "../fixtures/demo.json";
import compactLift from "../fixtures/compact_lift.json";
import liftHouse from "../fixtures/lift_house.json";
import { buildModel } from "../features/viewer3d/build";
import { wayKeeper } from "../features/viewer3d/furniture";
import { frameOf, toScene } from "../features/viewer3d/model";
import {
  blockedAt, framing, groundAt, liftArrival, liftLanding, obstaclesFor, outsideSpot, roomAt, roomSpot, sideCompass, sideVectors, stairArrival,
  startSpot,
} from "../features/viewer3d/navigation";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan; // road to the east (+X)
const model = buildModel(plan);
const f = frameOf(plan);
const [fx0, fz0, fx1, fz1] = model.footprint;
const centre = [(fx0 + fx1) / 2, (fz0 + fz1) / 2];
/** where a turn of the head looks (rotation about Y; 0 looks toward -Z) */
const looking = (yaw: number) => [-Math.sin(yaw), -Math.cos(yaw)];

describe("the sides of the building", () => {
  it("names the front as the road side, and left and right as seen from the road", () => {
    expect(sideVectors("east")).toEqual({ front: [1, 0], back: [-1, 0], right: [0, -1], left: [0, 1] });
    expect(sideCompass("east", "left")).toBe("south");
    expect(sideCompass("east", "right")).toBe("north");
    expect(sideCompass("south", "left")).toBe("west");
    expect(sideCompass("north", "back")).toBe("south");
  });

  it("frames each side from that side, and the whole building from above", () => {
    for (const side of ["front", "back", "left", "right"] as const) {
      const v = sideVectors(plan.plot.road_side)[side];
      const fr = framing(model, plan, "exterior", 0, null, side);
      const d = [fr.position.x - fr.target.x, fr.position.z - fr.target.z];
      expect((d[0] * v[0] + d[1] * v[1]) / Math.hypot(d[0], d[1])).toBeGreaterThan(0.9);
    }
    const above = framing(model, plan, "exterior", 0, null, "above");
    expect(above.position.y - above.target.y).toBeGreaterThan(Math.hypot(above.position.x - above.target.x, above.position.z - above.target.z));
  });
});

describe("walking", () => {
  const ground = obstaclesFor(model, 0);

  it("can pass every doorway: nothing solid in the gap or just inside it on either side (a stair's first step aside)", () => {
    for (const fl of plan.floors) {
      const obs = obstaclesFor(model, fl.level);
      const stairs = new Set(fl.rooms.filter((r) => r.type === "staircase").map((r) => r.id));
      for (const o of fl.openings.filter((x) => x.kind !== "window" && x.kind !== "ventilator" && !x.rooms.some((id) => stairs.has(id)))) {
        const w = fl.walls.find((x) => x.id === o.wall_id)!;
        const half = (o.orientation === "h" ? w.rect.h : w.rect.w) / 2 + 400; // a step through
        for (const s of [-1, 0, 1]) {
          const [x, y] = o.orientation === "h" ? [o.center[0], w.rect.y + w.rect.h / 2 + s * half] : [w.rect.x + w.rect.w / 2 + s * half, o.center[1]];
          const [X, Z] = toScene(f, x, y);
          // (a doorway into a staircase leads onto its flight: the walk climbs with its Up / Down buttons)
          // stepping outside through the main door lands on the entrance steps, which do not block
          expect(blockedAt(obs, X, Z), `${o.id} (${o.kind}) at step ${s}`).toBe(false);
        }
      }
    }
  });

  it("is stopped by walls", () => {
    const wall = model.parts.find((p) => p.layer === "ext_wall" && p.storey === 0 && p.solid)!;
    expect(blockedAt(ground, (wall.box.min[0] + wall.box.max[0]) / 2, (wall.box.min[2] + wall.box.max[2]) / 2)).toBe(true);
  });

  it("starts just inside the front door, in the room it opens into, looking into it", () => {
    const s = startSpot(model, 0);
    expect(blockedAt(ground, s.x, s.z)).toBe(false);
    const room = roomAt(model, 0, s.x, s.z)!;
    expect(room.id).toBe(plan.floors[0].entrance_room_id);
    const [lx, lz] = looking(s.yaw);
    const toCentre = [room.center[0] - s.x, room.center[2] - s.z];
    expect(lx * toCentre[0] + lz * toCentre[1]).toBeGreaterThan(0);
  });

  it("stands in a free corner of any room, looking across it", () => {
    for (const room of model.rooms.filter((r) => !["void", "shaft", "lift"].includes(r.type))) {
      const s = roomSpot(model, room);
      expect(roomAt(model, room.storey, s.x, s.z)?.id, room.name).toBe(room.id);
      if (room.type !== "staircase") expect(blockedAt(obstaclesFor(model, room.storey), s.x, s.z), room.name).toBe(false);
    }
  });

  it("stands outside on each side, beyond the building, facing it, with the eye on the ground", () => {
    for (const side of ["front", "back", "left", "right"] as const) {
      const s = outsideSpot(model, plan.plot.road_side, side);
      const outside = s.x < fx0 || s.x > fx1 || s.z < fz0 || s.z > fz1;
      expect(outside, side).toBe(true);
      expect(blockedAt(ground, s.x, s.z), side).toBe(false);
      const [lx, lz] = looking(s.yaw);
      expect(lx * (centre[0] - s.x) + lz * (centre[1] - s.z), side).toBeGreaterThan(0);
      expect(groundAt(model, 0, s.x, s.z)).toBeCloseTo(-model.heights.plinth, 6);
    }
    expect(outsideSpot(model, "east", "front").x).toBeGreaterThan(fx1 + 3); // far enough back to see the front whole
  });

  it("knows the floor under the walker: the plinth indoors, the ground outside, each storey upstairs", () => {
    expect(groundAt(model, 0, centre[0], centre[1])).toBe(0);
    expect(groundAt(model, 0, fx1 + 2, centre[1])).toBeCloseTo(-model.heights.plinth, 6);
    expect(groundAt(model, 1, centre[0], centre[1])).toBeCloseTo(model.heights.storey, 6);
    const parking = model.rooms.find((r) => r.type === "parking" && r.storey === 0);
    if (parking) expect(groundAt(model, 0, parking.center[0], parking.center[2])).toBeCloseTo(-model.heights.plinth, 6);
  });

  it("takes the stairs to the floor above, arriving in its staircase", () => {
    const stair = model.rooms.find((r) => r.storey === 0 && r.type === "staircase")!;
    const s = stairArrival(model, stair, 1)!;
    expect(roomAt(model, 1, s.x, s.z)?.type).toBe("staircase");
    expect(blockedAt(obstaclesFor(model, 1), s.x, s.z)).toBe(false);
  });

  it("walks the corridor of every storey of an apartment building", () => {
    const apt = buildModel(apartment.plan as unknown as BuildingPlan);
    for (const st of apt.storeys) {
      const s = startSpot(apt, st.storey);
      expect(blockedAt(obstaclesFor(apt, st.storey), s.x, s.z), `storey ${st.storey}`).toBe(false);
    }
  });
});

describe("furniture leaves the way through every room", () => {
  /** Walking from one door of a room to another: a breadth-first search on a 10 cm grid inside the room, past
   * the walker's obstacles (furniture, walls), from a point just inside each door. */
  function walkable(p: BuildingPlan): { checked: number; blocked: string[] } {
    const m = buildModel(p);
    const fr = frameOf(p);
    const blocked: string[] = [];
    let checked = 0;
    for (const fl of p.floors) {
      const obstacles = obstaclesFor(m, fl.level);
      for (const room of fl.rooms.filter((r) => ["living", "dining", "family_lounge", "bedroom", "kitchen", "study"].includes(r.type))) {
        const doors = fl.openings.filter((o) => o.rooms.includes(room.id) && !["window", "ventilator"].includes(o.kind));
        if (doors.length < 2) continue;
        checked += 1;
        const info = m.rooms.find((r) => r.id === room.id && r.storey === fl.level)!;
        const [x0, z0, x1, z1] = info.area;
        const inside = (o: (typeof doors)[number]) => {
          const [dx, dz] = toScene(fr, o.center[0], o.center[1]);
          const [cx, cz] = [(x0 + x1) / 2, (z0 + z1) / 2];
          // just inside the door, toward the room
          return o.orientation === "h" ? [dx, dz + Math.sign(cz - dz) * 0.45] : [dx + Math.sign(cx - dx) * 0.45, dz];
        };
        const cell = (x: number, z: number) => `${Math.round((x - x0) / 0.1)},${Math.round((z - z0) / 0.1)}`;
        const free = (x: number, z: number) => x > x0 + 0.2 && x < x1 - 0.2 && z > z0 + 0.2 && z < z1 - 0.2 && !blockedAt(obstacles, x, z, 0.2);
        const [sx, sz] = inside(doors[0]);
        const seen = new Set([cell(sx, sz)]);
        const queue = [[sx, sz]];
        while (queue.length) {
          const [x, z] = queue.shift()!;
          for (const [ax, az] of [[0.1, 0], [-0.1, 0], [0, 0.1], [0, -0.1]]) {
            const [nx, nz] = [x + ax, z + az];
            if (!free(nx, nz) || seen.has(cell(nx, nz))) continue;
            seen.add(cell(nx, nz));
            queue.push([nx, nz]);
          }
        }
        for (const d of doors.slice(1)) {
          const [tx, tz] = inside(d);
          const near = [...seen].some((k) => {
            const [i, j] = k.split(",").map(Number);
            return Math.hypot(x0 + i * 0.1 - tx, z0 + j * 0.1 - tz) < 0.3;
          });
          if (!near) blocked.push(`${fl.name} ${room.name}: ${doors[0].id} → ${d.id}`);
        }
      }
    }
    return { checked, blocked };
  }

  it("so a person can walk between any two doors of a furnished room", () => {
    const res = walkable(plan);
    expect(res.checked).toBeGreaterThan(0);
    expect(res.blocked).toEqual([]);
  });
});

describe("keeping a way through a room", () => {
  // a 5 x 3.3 m living room: a door near the east end of the south wall, a wide opening in the middle of the west wall
  const room = { x0: 0, y0: 0, x1: 5000, y1: 3300 };
  const blocks = wayKeeper(room, [[4000, 450], [450, 1650]]);

  it("passes over a piece that would cut one door off from the other", () => {
    // a long sofa across the room's middle, from the west wall almost to the east wall
    expect(blocks({ x0: 0, y0: 1300, x1: 4800, y1: 2200 }, [])).toBe(true);
    // a table standing right in the doorway's way in
    expect(blocks({ x0: 3500, y0: 300, x1: 4500, y1: 1000 }, [])).toBe(true);
  });

  it("accepts pieces that leave a way round them", () => {
    // a sofa against the north wall, a coffee table in front of it, a TV console on the south wall's west part
    const taken = [{ x0: 1200, y0: 2400, x1: 3600, y1: 3300 }, { x0: 1800, y0: 1700, x1: 3000, y1: 2150 }];
    expect(blocks({ x0: 600, y0: 0, x1: 2400, y1: 450 }, taken)).toBe(false);
  });
});

describe("the stairs and the lift connect the floors", () => {
  const lp = liftHouse.plan as unknown as BuildingPlan;
  const lm = buildModel(lp);
  const H = lm.heights.storey;

  it("lets a walker climb the stairs from one floor to the next, step by step", () => {
    for (const w of lm.stairWalks) {
      const [f1, landing, f2] = w.parts;
      const along = (p: typeof f1, t: number): [number, number] => {
        const [x0, z0, x1, z1] = p.area;
        if (p.from === p.to) return [(x0 + x1) / 2, (z0 + z1) / 2]; // the landing: flat, its middle
        const c = p.from + (p.to - p.from) * t;
        return p.axis === "x" ? [c, (z0 + z1) / 2] : [(x0 + x1) / 2, c];
      };
      const e = w.storey * H;
      // up flight 1 to the landing, along the landing, up flight 2 to the floor above, never a jump over 0.4 m
      const path = [...[0, 0.25, 0.5, 0.75, 1].map((t) => along(f1, t)), along(landing, 0), ...[0, 0.25, 0.5, 0.75, 1].map((t) => along(f2, t))];
      let y = e;
      for (const [x, z] of path) {
        const g = groundAt(lm, w.storey, x, z, y);
        expect(g - y).toBeLessThan(0.4 + 1e-6);
        expect(g).toBeGreaterThanOrEqual(y - 1e-6);
        y = g;
      }
      expect(y).toBeCloseTo(e + H, 2);
      // the treads are walked on, not walked into
      const [mx, mz] = along(f1, 0.5);
      expect(blockedAt(obstaclesFor(lm, w.storey), mx, mz, 0.05)).toBe(false);
    }
  });

  it.each([["a proper stair (a floor landing at its foot)", liftHouse.plan], ["a compact stair (a tight plot)", compactLift.plan]])(
    "lets a person walk %s from each floor's stair lobby up to the next one and back down", (_, raw) => {
    const lp = raw as unknown as BuildingPlan;
    const lm = buildModel(lp);
    const R = 0.25;
    const route = (st: number): [number, number][] => {
      const [f1, , f2] = lm.stairWalks.find((s) => s.storey === st)!.parts;
      const mid = (p: typeof f1) => (p.axis === "x" ? (p.area[1] + p.area[3]) / 2 : (p.area[0] + p.area[2]) / 2);
      const pt = (p: typeof f1, along: number): [number, number] => (p.axis === "x" ? [along, mid(p)] : [mid(p), along]);
      // in front of the stair's opening, through it onto the floor landing (each floor)
      const door = (storey: number): [[number, number], [number, number]] => {
        const fl = lp.floors.find((x) => x.level === storey)!;
        const o = fl.openings.find((q) => q.kind === "opening" && q.rooms.includes(fl.stair!.room_id))!;
        const [ox, oz] = toScene(frameOf(lp), o.center[0], o.center[1]);
        const lobby = lm.rooms.find((r) => r.storey === storey && r.type === "lobby")!;
        const n = o.orientation === "h" ? [0, Math.sign(lobby.center[2] - oz)] : [Math.sign(lobby.center[0] - ox), 0];
        return [[ox + n[0] * 0.5, oz + n[1] * 0.5], [ox - n[0] * 0.5, oz - n[1] * 0.5]];
      };
      const lobby = (storey: number): [number, number] => {
        const r = lm.rooms.find((x) => x.storey === storey && x.type === "lobby")!;
        return [r.center[0], r.center[2]];
      };
      const onLanding = f1.to + Math.sign(f1.to - f1.from) * 0.6; // a step onto the turning landing before turning
      const [inA, stairA] = door(st);
      const [inB, stairB] = door(st + 1);
      // off the top of flight 2 onto the floor beside it (the floor landing, or the floor over the well beside the
      // first steps of flight 1), then to the opening
      const st0 = lp.floors.find((x) => x.level === st)!.stair!;
      const footMm = (st0.axis === "y" ? st0.rect.h : st0.rect.w) - st0.landing_depth - st0.treads_per_flight * st0.tread_mm;
      const d2 = Math.sign(f2.to - f2.from);
      const top = f2.to - d2 * 0.3;
      const wellMid = (mid(f1) + mid(f2)) / 2;
      // with a floor landing, straight on onto it; on a compact stair, sideways onto the floor over the well
      const off: [number, number] = footMm >= 600 ? pt(f2, f2.to + d2 * 0.45) : f2.axis === "x" ? [top, wellMid] : [wellMid, top];
      return [lobby(st), inA, stairA, pt(f1, f1.from), pt(f1, f1.to), pt(f1, onLanding), pt(f2, onLanding), pt(f2, f2.from),
        pt(f2, top), off, stairB, inB, lobby(st + 1)];
    };
    // the walker's own rules (CameraRigs' WalkRig): blocked by obstacles of the storey in focus, feet on groundAt,
    // the storey in focus changing past half a storey
    const walkRoute = (way: [number, number][], from: number): { storey: number; feet: number; blocked: string | null } => {
      let focus = from;
      let y = from * H;
      for (let i = 0; i < way.length - 1; i++) {
        const [a, b] = [way[i], way[i + 1]];
        const n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 0.05);
        for (let k = 0; k <= n; k++) {
          const [x, z] = [a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n];
          if (blockedAt(obstaclesFor(lm, focus), x, z, R)) return { storey: focus, feet: y, blocked: `leg ${i} at ${x.toFixed(2)}, ${z.toFixed(2)}` };
          const g = groundAt(lm, focus, x, z, y);
          // (the walker never drops or climbs more than a step at once)
          if (Math.abs(g - y) > 0.5) return { storey: focus, feet: y, blocked: `a drop of ${(y - g).toFixed(2)} m on leg ${i}` };
          y = g;
          const s = lm.storeys.find((v) => v.storey === focus)!;
          const next = lm.storeys.find((v) => v.storey === focus + (y > s.elevation ? 1 : -1));
          if (next && Math.abs(y - next.elevation) < Math.abs(y - s.elevation) - 0.05 && Math.abs(y - s.elevation) > H / 2) focus = next.storey;
        }
      }
      return { storey: focus, feet: y, blocked: null };
    };
    for (const s of lm.storeys.slice(0, -1)) {
      expect(walkRoute(route(s.storey), s.storey), `up from storey ${s.storey}`).toEqual({ storey: s.storey + 1, feet: expect.closeTo((s.storey + 1) * H, 2), blocked: null });
      expect(walkRoute([...route(s.storey)].reverse(), s.storey + 1), `down to storey ${s.storey}`).toEqual({ storey: s.storey, feet: expect.closeTo(s.storey * H, 2), blocked: null });
    }
  });

  it("fences the stairs: glass balustrades along the flights, a guard rail round the open well at the top", () => {
    const top = lm.storeys[lm.storeys.length - 1].storey;
    const names = lm.parts.map((p) => p.name);
    expect(names.some((n) => /Flight1_Balustrade\d+_Glass$/.test(n))).toBe(true);
    expect(names.some((n) => /Flight2_Balustrade\d+_Handrail$/.test(n))).toBe(true);
    expect(lm.parts.filter((p) => p.name.includes("_Guard") && p.storey === top && p.solid).length).toBeGreaterThan(0);
    // standing on the top floor beside the open well, the step into it is refused: it is far more than a step
    const w = lm.stairWalks.find((x) => x.storey === top - 1)!;
    const [hx0, hz0, hx1, hz1] = w.holes![0];
    const [cx, cz] = [(hx0 + hx1) / 2, (hz0 + hz1) / 2];
    expect(top * H - groundAt(lm, top, cx, cz, top * H)).toBeGreaterThan(0.5);
  });

  it("has the lift open onto its lobby on every floor, and steps the rider out into it", () => {
    for (const s of lm.storeys) {
      const at = liftLanding(lm, s.storey);
      expect(at?.hall.type, `storey ${s.storey}`).toBe("lobby");
      const out = liftArrival(lm, s.storey)!;
      expect(roomAt(lm, s.storey, out.x, out.z)?.id).toBe(at!.hall.id);
      expect(blockedAt(obstaclesFor(lm, s.storey), out.x, out.z)).toBe(false);
    }
    // its landing doors are solid: nobody walks into the shaft
    expect(lm.parts.filter((p) => /LiftDoor(Left|Right)$/.test(p.name)).every((p) => p.solid)).toBe(true);
    expect(lm.parts.some((p) => p.name.endsWith("LiftCar_Roof"))).toBe(true);
    expect(lm.parts.filter((p) => p.name.endsWith("LiftCallButton"))).toHaveLength(lm.storeys.length);
  });
});
