// House types and building features a description can ask for, and which of them are drawn today.
// Mirrors backend/app/domain/house_types.py (the server re-checks everything on validate).
import { PRESETS, syncFloors } from "./requirements";
import type { FloorRequirements, HouseType, RequirementsInput } from "./types";

export const MAX_FLOORS = 6; // G+5
/** apartment buildings: storeys including the stilt floor (G+39), and the flats on each floor */
export const MAX_APARTMENT_FLOORS = 40;
export const FLATS_PER_FLOOR = [2, 3, 4, 6, 8];
const APARTMENT_START_FLOORS = 5; // G+4
/** from this many floors a lift is worth offering */
export const LIFT_FROM_FLOORS = 3;

export const HOUSE_TYPES: Record<HouseType, { label: string; summary: string; available: boolean; floors?: number; instead?: string }> = {
  independent: {
    label: "Independent house", available: true,
    summary: "A standalone house with one main entrance. With more floors, the front door opens into an entrance lobby with the staircase, and each floor's home is entered from its landing (family or rental floors). For one home over two or three floors with an inside staircase, choose a duplex or triplex.",
  },
  duplex: { label: "Duplex", summary: "One home spread over two floors, joined by an inside staircase.", available: true, floors: 2 },
  triplex: { label: "Triplex", summary: "One home spread over three floors, joined by an inside staircase.", available: true, floors: 3 },
  stilt: {
    label: "Stilt parking + home above", summary: "An open parking floor at ground level with the home on the floors above, reached by a staircase (and lift) in a lobby of their own.",
    available: true,
  },
  flats_per_floor: {
    label: "Separate flat on each floor", summary: "Each floor is its own flat with its own kitchen and front door (builder floors, rental floors).",
    available: true, instead: "For several flats on one floor, choose an apartment building.",
  },
  twin: {
    label: "Twin / semi-detached houses", summary: "Two homes side by side sharing one wall. The rooms you choose are for one home.",
    available: true,
  },
  apartment: {
    label: "Apartment building",
    summary: "Several flats on each floor around a common staircase and lift, over stilt parking (a concept: one typical floor plan).",
    available: true,
  },
};

export interface ComingSoon {
  id: string;
  title: string;
  detail: string;
  /** false: planned anyway, just not drawn exactly as asked */
  blocking: boolean;
  fix?: { label: string; touched: string[]; apply: (d: RequirementsInput) => void };
}

/** What the request asks for that is not drawn yet, each with a one-click way to plan without it. */
export function notBuiltYet(req: RequirementsInput): ComingSoon[] {
  const b = req.building;
  const out: ComingSoon[] = [];
  const kind = HOUSE_TYPES[b.house_type ?? "independent"];
  if (!kind.available) {
    out.push({
      id: "house_type", title: `${kind.label} — coming soon`, detail: kind.instead ?? "", blocking: true,
      fix: {
        label: "Plan an independent house instead", touched: ["building.house_type"],
        apply: (d) => {
          d.building.house_type = "independent";
          d.building.units_per_floor = null;
          for (const f of d.floors) f.use = "home";
        },
      },
    });
  } else if ((b.units_per_floor ?? 1) > 1 && b.house_type !== "apartment") {
    out.push({
      id: "units", title: `${b.units_per_floor} flats on each floor make an apartment building`,
      detail: "Several flats on one floor are planned as an apartment building, over stilt parking.", blocking: true,
      fix: { label: "Make it an apartment building", touched: ["building.house_type"], apply: (d) => applyHouseType(d, "apartment") },
    });
  }
  if (b.house_type === "apartment" && (b.floors ?? 1) > MAX_APARTMENT_FLOORS) {
    out.push({
      id: "floors", title: `G+${(b.floors ?? 1) - 1} — not planned yet`, detail: `Apartment buildings up to G+${MAX_APARTMENT_FLOORS - 1} are planned today.`,
      blocking: true,
      fix: { label: `Use G+${MAX_APARTMENT_FLOORS - 1}`, touched: ["building.floors"], apply: (d) => { d.building.floors = MAX_APARTMENT_FLOORS; } },
    });
  } else if (b.house_type !== "apartment" && (b.floors ?? 1) > MAX_FLOORS) {
    out.push({
      id: "floors", title: `G+${(b.floors ?? 1) - 1} — coming soon`, detail: `Houses up to G+${MAX_FLOORS - 1} are planned today.`,
      blocking: true,
      fix: {
        label: `Use G+${MAX_FLOORS - 1}`, touched: ["building.floors"],
        apply: (d) => { d.building.floors = MAX_FLOORS; d.floors = syncFloors(d.floors, MAX_FLOORS); },
      },
    });
  }
  if (b.stair_type === "external") {
    out.push({
      id: "stair", title: "Outside staircase — coming soon", detail: "Use the inside staircase for now.", blocking: true,
      fix: { label: "Use an inside staircase", touched: ["building.stair_type"], apply: (d) => { d.building.stair_type = "internal"; } },
    });
  }
  return out;
}

/** Halls that can be double height (open to the floor above). */
export const DOUBLE_HEIGHT_TYPES = ["living", "family_lounge", "dining"];

/** Besides the parking, lobby and staircase, a stilt floor may hold these (backend STILT_ROOMS). */
const STILT_ROOMS: string[] = ["store", "bathroom"];

/** A stilt house's (and an apartment building's) ground floor is its parking floor: no rooms to choose there. */
export function isStiltGround(req: RequirementsInput, level: number): boolean {
  const t = req.building.house_type;
  return level === 0 && (t === "stilt" || t === "apartment" || req.floors.some((f) => f.level === 0 && f.use === "parking"));
}

/** A basement kept for parking: it may have no rooms of its own (the parking is planned on its own). */
export function isParkingBasement(req: RequirementsInput, level: number): boolean {
  return level < 0 && !!req.building.basement && req.building.basement_use === "parking";
}

/** The floors whose rooms are chosen: every storey; for an apartment building, the stilt floor and one flat
 * (level 1) that every flat on every floor is planned from. */
export function roomFloors(req: RequirementsInput): FloorRequirements[] {
  if (req.building.house_type !== "apartment") {
    // a stilt ground floor is not chosen in the form: a home's rooms left there from before the switch are
    // not sent (a store or toilet a description put there is kept)
    return syncFloors(req.floors, req.building.floors ?? 1).map((f) =>
      isStiltGround(req, f.level) && f.rooms.some((r) => !STILT_ROOMS.includes(r.type)) ? { ...f, rooms: [] } : f);
  }
  const given = req.floors.filter((f) => f.level >= 0 && f.rooms.length);
  const flat = given.find((f) => f.level === 1) ?? given.find((f) => f.level === 0) ?? given[0];
  return [{ level: 0, rooms: [] }, { level: 1, rooms: flat ? flat.rooms : [] }];
}

/** Switch the draft to a house type, with the floors it implies (an apartment building starts at G+4, 4 flats
 * per floor, 2BHK; leaving it brings the floors back within a house's limit). */
export function applyHouseType(d: RequirementsInput, k: HouseType): void {
  const count = d.building.floors ?? 1;
  d.building.house_type = k;
  if (k === "apartment") {
    d.building.floors = Math.max(APARTMENT_START_FLOORS, count);
    d.building.units_per_floor ??= 4;
    d.building.basement = false;
    d.floors = roomFloors(d);
    const flat = d.floors.find((f) => f.level === 1)!;
    if (!flat.rooms.length) flat.rooms = PRESETS["2bhk"].rooms.map((r) => ({ ...r }));
    return;
  }
  if ((d.building.units_per_floor ?? 1) > 1) d.building.units_per_floor = null;
  const n = HOUSE_TYPES[k].floors ?? (k === "stilt" || k === "flats_per_floor" ? Math.max(2, count) : Math.min(count, MAX_FLOORS));
  d.building.floors = n;
  d.floors = syncFloors(d.floors, n);
  if (k === "stilt") {
    // the ground floor becomes the parking: rooms chosen there move up to a first floor that is empty or
    // still holds only the starter rooms
    const ground = d.floors.find((f) => f.level === 0)!;
    const first = d.floors.find((f) => f.level === 1)!;
    if (ground.rooms.some((r) => !STILT_ROOMS.includes(r.type))) {
      if (!first.rooms.length || d.provenance["floors.1.rooms"] === "default") {
        first.rooms = ground.rooms;
        d.provenance["floors.1.rooms"] = d.provenance["floors.0.rooms"] ?? "user_form";
      }
      ground.rooms = [];
    }
  }
}

/** An apartment building's core by its height, as the planner sizes it (about 3 m per storey): a second
 * staircase above 15 m, lifts from G+4 (about one per 40 flats, two from G+10). */
export function apartmentCore(storeys: number, flatsPerFloor: number, lift: boolean | null | undefined): { lifts: number; stairs: number } {
  const stairs = storeys * 3 > 15 ? 2 : 1;
  if (storeys < 5 && !lift) return { lifts: 0, stairs };
  const flats = flatsPerFloor * (storeys - 1);
  return { lifts: Math.min(4, Math.max(1, Math.ceil(flats / 40), storeys > 10 ? 2 : 1)), stairs };
}

/** Changing the floor count away from a duplex/triplex makes it an independent house (no conflicting answers). */
export function typeForFloors(req: RequirementsInput, floors: number): HouseType {
  const t = req.building.house_type ?? "independent";
  const fixed = HOUSE_TYPES[t].floors;
  return fixed !== undefined && fixed !== floors ? "independent" : t;
}
