import { describe, expect, it } from "vitest";
import { applyHouseType, roomFloors } from "../lib/houseTypes";
import { emptyRequirements, PRESETS } from "../lib/requirements";

const twoBhk = () => PRESETS["2bhk"].rooms.map((r) => ({ ...r }));

describe("stilt ground floor", () => {
  it("does not send rooms hidden on the parking floor (left from before the switch)", () => {
    const d = emptyRequirements();
    d.building.house_type = "stilt";
    d.building.floors = 4;
    d.floors = [0, 1, 2, 3].map((level) => ({ level, rooms: twoBhk() }));
    const sent = roomFloors(d);
    expect(sent[0].rooms).toEqual([]);
    expect(sent.slice(1).every((f) => f.rooms.length === twoBhk().length)).toBe(true);
  });

  it("keeps a store a description put on the stilt floor", () => {
    const d = emptyRequirements();
    d.building.house_type = "stilt";
    d.building.floors = 2;
    const store = { ...twoBhk()[0], type: "store" as const };
    d.floors = [{ level: 0, rooms: [store] }, { level: 1, rooms: twoBhk() }];
    expect(roomFloors(d)[0].rooms).toEqual([store]);
  });

  it("moves the ground floor's rooms up to an empty first floor when switching to stilt", () => {
    const d = emptyRequirements();
    d.building.floors = 2;
    d.floors = [{ level: 0, rooms: twoBhk() }, { level: 1, rooms: [] }];
    applyHouseType(d, "stilt");
    expect(d.floors[0].rooms).toEqual([]);
    expect(d.floors[1].rooms).toEqual(twoBhk());
  });

  it("replaces the first floor's starter rooms with the ground floor's", () => {
    const d = emptyRequirements();
    d.building.floors = 2;
    d.floors = [{ level: 0, rooms: twoBhk() }, { level: 1, rooms: PRESETS.upper2.rooms.map((r) => ({ ...r })) }];
    d.provenance["floors.1.rooms"] = "default";
    applyHouseType(d, "stilt");
    expect(d.floors[0].rooms).toEqual([]);
    expect(d.floors[1].rooms).toEqual(twoBhk());
  });

  it("keeps a first floor that was already chosen", () => {
    const d = emptyRequirements();
    d.building.floors = 2;
    const lounge = PRESETS.upper2.rooms.map((r) => ({ ...r }));
    d.floors = [{ level: 0, rooms: twoBhk() }, { level: 1, rooms: lounge }];
    applyHouseType(d, "stilt");
    expect(d.floors[0].rooms).toEqual([]);
    expect(d.floors[1].rooms).toEqual(lounge);
  });
});
