// Walking on foot, shared by first-person Walk and third-person Character: the same step (walls, furniture, the
// stairs, the storeys), and the Character mode's own camera, gait and figure.

import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import demo from "../fixtures/demo.json";
import liftHouse from "../fixtures/lift_house.json";
import { buildModel } from "../features/viewer3d/build";
import {
  CHARACTER_HEIGHT, characterOpacity, followCamera, FOLLOW_LIMITS, moveDirection, QUARTER_VIEW,
} from "../features/viewer3d/CharacterRig";
import { CHARACTER_META } from "../features/viewer3d/assets";
import Live3DView from "../features/viewer3d/Live3DView";
import {
  blockedAt, groundAt, maxStep, obstaclesFor, onFoot, roomAt, startSpot, stepWalker, storeyReached,
} from "../features/viewer3d/navigation";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;
const model = buildModel(plan);
const ground = obstaclesFor(model, 0);

describe("one step on foot", () => {
  it("moves freely across an open floor", () => {
    const s = startSpot(model, 0);
    const feet = groundAt(model, 0, s.x, s.z);
    const [x, z] = stepWalker(model, 0, ground, s.x, s.z, feet, 0.01, 0);
    expect(x).toBeCloseTo(s.x + 0.01, 6);
    expect(z).toBeCloseTo(s.z, 6);
  });

  it("is stopped by a wall, and slides along it", () => {
    // a free spot just inside an outside wall, with room to slide along it
    let spot: { x: number; z: number; into: number } | null = null;
    for (const wall of model.parts.filter((p) => p.layer === "ext_wall" && p.storey === 0 && p.solid && p.box.max[0] - p.box.min[0] > 2)) {
      for (let x = wall.box.min[0] + 0.5; x < wall.box.max[0] - 0.7 && !spot; x += 0.25) {
        for (const z of [wall.box.min[2] - 0.35, wall.box.max[2] + 0.35]) {
          if (!roomAt(model, 0, x, z) || blockedAt(ground, x, z) || blockedAt(ground, x + 0.2, z)) continue;
          spot = { x, z, into: z < wall.box.min[2] ? 0.3 : -0.3 };
          break;
        }
      }
      if (spot) break;
    }
    expect(spot).not.toBeNull();
    const { x: x0, z: z0, into } = spot!;
    const [x, z] = stepWalker(model, 0, ground, x0, z0, groundAt(model, 0, x0, z0), 0.2, into);
    expect(z).toBeCloseTo(z0, 6); // not through the wall
    expect(x).toBeCloseTo(x0 + 0.2, 6); // but along it
  });

  it("never drops or climbs more than a step", () => {
    expect(maxStep(model)).toBeGreaterThanOrEqual(0.5);
    const lm = buildModel(liftHouse.plan as unknown as BuildingPlan);
    const w = lm.stairWalks[0];
    const [f1] = w.parts;
    const [x0, z0, x1, z1] = f1.area;
    // standing on the ground floor beside the flight's top end, a walker cannot leap up onto it
    const feet = w.storey * lm.heights.storey;
    const topEnd: [number, number] = f1.axis === "x" ? [f1.to, (z0 + z1) / 2] : [(x0 + x1) / 2, f1.to];
    const g = groundAt(lm, w.storey, topEnd[0], topEnd[1], feet + 5);
    if (g - feet > maxStep(lm)) {
      const obs = obstaclesFor(lm, w.storey);
      const from: [number, number] = f1.axis === "x" ? [topEnd[0] + 0.3, topEnd[1]] : [topEnd[0], topEnd[1] + 0.3];
      const [x, z] = stepWalker(lm, w.storey, obs, from[0], from[1], feet, topEnd[0] - from[0], topEnd[1] - from[1]);
      expect([x, z]).not.toEqual(topEnd);
    }
  });

  it("moves to the next storey past half way up the stairs, and not before", () => {
    const lm = buildModel(liftHouse.plan as unknown as BuildingPlan);
    const H = lm.heights.storey;
    expect(storeyReached(lm, 0, 0.2)).toBeNull();
    expect(storeyReached(lm, 0, H * 0.4)).toBeNull();
    expect(storeyReached(lm, 0, H * 0.9)).toBe(1);
    expect(storeyReached(lm, 1, H * 0.1)).toBe(0);
  });

  it("is shared by Walk and Character (both on foot); the other views are not", () => {
    expect(["walk", "character"].map((m) => onFoot(m as never))).toEqual([true, true]);
    expect(["exterior", "top", "interior", "cutaway"].map((m) => onFoot(m as never))).toEqual([false, false, false, false]);
  });
});

describe("the character's size", () => {
  it("is well under a door's 2.1 m, as the cartoon figure is about as broad as it is tall", () => {
    // at 1.7 m it stood as tall as the door and filled the doorway
    expect(CHARACTER_HEIGHT).toBeLessThanOrEqual(1.4);
    expect(CHARACTER_HEIGHT).toBeGreaterThanOrEqual(1.1);
  });
});

describe("the character's camera", () => {
  const open = () => false;
  const f = { yaw: 0, pitch: 0.35, distance: 3.2 };

  it("stands behind and above the character, looking at its head", () => {
    const c = followCamera(0, 0, 0, f, open, null);
    // yaw 0: the camera looks toward -z, so it stands on +z
    expect(c.position[2]).toBeGreaterThan(2.5);
    expect(c.position[1]).toBeGreaterThan(CHARACTER_HEIGHT);
    expect(c.target[1]).toBeCloseTo(CHARACTER_HEIGHT * 0.88, 5);
  });

  it("comes in front of a wall that would hide the character, rising to look over its head", () => {
    const wallAt = 1.2;
    const c = followCamera(0, 0, 0, f, (_x, z) => z > wallAt, null);
    expect(c.position[2]).toBeLessThan(wallAt);
    expect(c.position[2]).toBeGreaterThan(0.3);
    expect(c.target[2]).toBeLessThan(0); // looking past the character, not into the back of its head
  });

  it("starts as a three-quarter view from above, far enough back to see the room round the character", () => {
    const [p0, p1] = FOLLOW_LIMITS.pitch;
    const [d0, d1] = FOLLOW_LIMITS.distance;
    expect(QUARTER_VIEW.pitch).toBeGreaterThanOrEqual(p0);
    expect(QUARTER_VIEW.pitch).toBeLessThanOrEqual(p1);
    expect(QUARTER_VIEW.distance).toBeGreaterThanOrEqual(d0);
    expect(QUARTER_VIEW.distance).toBeLessThanOrEqual(d1);
    // never dragged down to eye level, where the opened-up floor's cut walls would show
    expect(p0).toBeGreaterThan(0.45);
    const c = followCamera(0, 0, 0, QUARTER_VIEW, () => false, null);
    const rise = c.position[1] - c.target[1];
    const back = Math.hypot(c.position[0] - c.target[0], c.position[2] - c.target[2]);
    expect((Math.atan2(rise, back) * 180) / Math.PI).toBeGreaterThan(40);
    expect(c.position[1]).toBeGreaterThan(5);
  });

  it("stays under the ceiling indoors", () => {
    const c = followCamera(0, 0, 0, { ...f, pitch: FOLLOW_LIMITS.pitch[1] }, open, 2.8);
    expect(c.position[1]).toBeLessThanOrEqual(2.8 - 0.12 + 1e-9);
  });

  it("moves the way the camera looks; the character fades when the camera is right behind its head", () => {
    const [x, z] = moveDirection(0, 1, 0);
    expect(x).toBeCloseTo(0, 6);
    expect(z).toBeCloseTo(-1, 6);
    const [sx] = moveDirection(0, 0, 1);
    expect(sx).toBeCloseTo(1, 6);
    // diagonal input is no faster than straight ahead
    expect(Math.hypot(...moveDirection(0.7, 1, 1))).toBeCloseTo(1, 6);
    expect(characterOpacity(3)).toBe(1);
    expect(characterOpacity(0.5)).toBeLessThan(0.3);
  });

  it("uses a CC0 Kenney character with idle, walk and run clips", () => {
    expect(CHARACTER_META.source).toMatch(/^kenney:/);
    expect(CHARACTER_META.clips).toEqual(expect.arrayContaining(["idle", "walk", "sprint"]));
    expect(CHARACTER_META.max[1] - CHARACTER_META.min[1]).toBeGreaterThan(0.3);
  });
});

describe("the WebGL fallback", () => {
  it("still says plainly that 3D needs WebGL, with the new modes in the viewer", () => {
    const { getByText } = render(<Live3DView plan={plan} revision={1} level={0} selectedRoom={null} onSelectRoom={() => {}} unit="ft" title="Demo" presentation="realistic" />);
    expect(getByText("3D needs WebGL")).toBeInTheDocument();
  });
});
