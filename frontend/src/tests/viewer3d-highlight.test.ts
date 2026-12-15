import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { edgePairs, environmentFor, ROOM_ENV_SCALE, roomWash, SELECT_COLOR } from "../features/viewer3d/Scene";
import type { SceneSelection } from "../features/viewer3d/identity";

const floor = { kind: "floor", id: "living", roomId: "living", storey: 0 } as unknown as SceneSelection;
const room = { kind: "room", id: "living", storey: 0 } as unknown as SceneSelection;

describe("selection highlight", () => {
  it("never washes the floor when standing in a room or when an object is selected", () => {
    for (const mode of ["interior", "walk", "character"] as const) {
      expect(roomWash(mode, room)).toBe(false);
      expect(roomWash(mode, floor)).toBe(false);
      expect(roomWash(mode, null)).toBe(false);
    }
    for (const mode of ["top", "cutaway", "exterior"] as const) expect(roomWash(mode, floor)).toBe(false);
  });

  it("washes the selected room faintly only from above", () => {
    for (const mode of ["top", "cutaway", "exterior"] as const) {
      expect(roomWash(mode, room)).toBe(true);
      expect(roomWash(mode, null)).toBe(true);
    }
  });

  it("outlines an object by its edges, as point pairs", () => {
    const edges = new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1), 30);
    const pairs = edgePairs(edges);
    expect(pairs).toHaveLength(24); // 12 edges of a box
    for (const p of pairs) expect(p.every((v) => Math.abs(v) === 0.5)).toBe(true);
    expect(SELECT_COLOR).toMatch(/^#[0-9a-f]{6}$/);
  });

  it("indoors reflects the room, not the blue sky (Standard), or the room's own picture (Realistic)", () => {
    expect(environmentFor(true, false)).toBe("room");
    expect(environmentFor(true, true)).toBe("probe");
    expect(environmentFor(false, false)).toBe("sky");
    expect(ROOM_ENV_SCALE).toBeGreaterThan(0);
    expect(ROOM_ENV_SCALE).toBeLessThanOrEqual(1);
  });
});
