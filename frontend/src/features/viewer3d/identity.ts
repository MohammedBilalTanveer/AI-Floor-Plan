// Which plan entity each 3D part belongs to: the wall, the opening (and which piece of it: leaf, frame, glass ...),
// the room's floor or ceiling, the stair, the furniture item, the roof, the site. Filled in once after the build, from
// the parts' own ids and labels, so a click on a merged mesh (mesh.ts keeps the part of every triangle) resolves to the
// object the user means, and a finish can be kept for that object (design/), never for a mesh index or a draw order.
//
// Furniture is built as many boxes and models per piece (a bed is its frame, mattress, duvet and headboard): the
// pieces of one item share an item id, "<kind><n>@<room id>" (the n-th bed in that room), and say whether the item is
// movable furniture or a built-in fixture (a kitchen counter, a WC, a wardrobe), which "Remove all furniture" keeps.

import type { BuildingPlan } from "../../lib/types";
import type { BuiltModel, MaterialKey, Part, PartRef, TargetKind } from "./model";

/** Furniture labels → the item they belong to, and whether it is movable. First match wins. */
const ITEMS: [RegExp, string, boolean][] = [
  [/^(BedFrame|BedPlinth|Mattress|Duvet|Headboard|Cushions|Pillow)/, "bed", true],
  [/^BedsideLamp/, "bedsideLamp", true],
  [/^BedsidePlant/, "plant", true],
  [/^Bedside(Left|Right)?/, "bedside", true],
  [/^(Sofa|SofaArm|SofaBack|SofaSeat)/, "sofa", true],
  [/^Armchair/, "armchair", true],
  [/^CoffeeTable/, "coffeeTable", true],
  [/^Rug/, "rug", true],
  [/^(Tv|TvConsole)$/, "tv", true],
  [/^TvWallPanel/, "featureWall", false],
  [/^FeatureWall/, "featureWall", false],
  [/^FloorLamp/, "floorLamp", true],
  [/^(DiningTable|Chair\d)/, "dining", true],
  [/^(Desk|DeskChair)/, "desk", true],
  [/^Bookshelf|^ShelfEnd/, "bookshelf", true],
  [/^(Plant|Planter|DeskPlant)/, "plant", true],
  [/^Vase/, "vase", true],
  [/^WallArt/, "wallArt", true],
  [/^BistroSet/, "bistroSet", true],
  [/^Wardrobe/, "wardrobe", false],
  [/^(Fridge|Freezer)/, "fridge", false],
  [/^(Counter|Sink|Tap|Hob|Burner|Chimney|OpenKitchen)/, "kitchen", false],
  [/^(Wc|Basin|Vanity|Shower|Mirror|Geyser|Towel)/, "bathroom", false],
  [/^(Pooja|Diya)/, "pooja", false],
  [/^WashingMachine/, "washingMachine", false],
  [/^AirConditioner/, "aircon", false],
  [/^(CeilingFan|CeilingLight|PendantLamp|Cove)/, "light", false],
  [/^Curtain/, "curtains", false],
];

/** Items a room has at most one of, whatever number of pieces they are built from. */
const SINGLE = new Set(["bed", "sofa", "coffeeTable", "tv", "dining", "desk", "bookshelf", "wardrobe", "fridge", "kitchen",
  "bathroom", "pooja", "washingMachine", "featureWall", "curtains"]);

/** An opening's piece, from its label. */
function openingComponent(label: string): string {
  if (/^Leaf/.test(label)) return "leaf";
  if (/^Handle/.test(label)) return "handle";
  if (/^(Jamb|Head|Frame|Mullion)/.test(label)) return "frame";
  if (/^Glass/.test(label)) return "glass";
  if (/^Grill/.test(label)) return "grill";
  if (/^Step/.test(label)) return "steps";
  if (/^WallLight/.test(label)) return "light";
  if (/^Lift/.test(label)) return "lift";
  return "surround"; // sills, sunshades, the window box, the stone surround and the canopy
}

/** A stair part's piece: the steps and landings, or the balustrade (glass, handrail, posts). */
function stairComponent(label: string): string {
  return /Glass|Rail|Post|Balust|Guard|Grill/i.test(label) ? "railing" : "steps";
}

/** Fills ``part.ref`` for every part of a freshly built model. */
export function attachRefs(parts: Part[], plan: BuildingPlan) {
  const walls = new Map<string, Set<string>>();
  const openings = new Map<string, Set<string>>();
  const stairs = new Set<string>();
  for (const fl of plan.floors) {
    for (const w of fl.walls) walls.set(w.id, new Set(w.rooms));
    for (const o of fl.openings) openings.set(o.id, new Set(o.rooms));
    for (const st of [fl.stair, ...(fl.extra_stairs ?? [])]) if (st) stairs.add(st.room_id);
  }
  // the n-th item of a kind in a room, per storey (copies of a repeated floor share their source's ids)
  const seen = new Map<string, { id: string; x: number; z: number }[]>();
  const itemId = (storey: string, roomId: string, kind: string, p: Part): string => {
    if (SINGLE.has(kind)) return `${kind}1@${roomId}`;
    const x = (p.box.min[0] + p.box.max[0]) / 2;
    const z = (p.box.min[2] + p.box.max[2]) / 2;
    const k = `${storey}|${roomId}|${kind}`;
    const list = seen.get(k) ?? [];
    // pieces standing together (a lamp's base and shade) are one item; one elsewhere in the room is another
    const near = list.find((it) => Math.hypot(it.x - x, it.z - z) < 0.45);
    if (near) return near.id;
    const id = `${kind}${list.length + 1}@${roomId}`;
    list.push({ id, x, z });
    seen.set(k, list);
    return id;
  };
  for (const p of parts) {
    const [head, ...rest] = p.id.split(":");
    const storeyPart = /^s-?\d+$/.test(head);
    const key = storeyPart ? rest[0] : head;
    let ref: PartRef;
    if (!storeyPart) {
      // roof:..., site:..., ctx / neighbours
      if (p.layer === "context") ref = { kind: "context", id: rest[0] ?? "street" };
      else if (head === "roof") ref = { kind: "roof", id: rest[0] ?? "slab", component: rest[0] };
      else ref = { kind: "site", id: rest[0] ?? "site", component: rest[0] };
    } else if (key === "floor") ref = { kind: "floor", id: rest[1], roomId: rest[1] };
    else if (key === "skirt") ref = { kind: "skirting", id: rest[1], roomId: rest[1] };
    else if (key === "dado") ref = { kind: "wall_tile", id: rest[1], roomId: rest[1] };
    else if (key === "ceil") ref = { kind: "ceiling", id: rest[1], roomId: rest[1] };
    else if (key === "plinth") ref = { kind: "plinth", id: "plinth" };
    else if (key === "slab") ref = { kind: "slab", id: "slab" };
    else if (key === "clad" || key === "fin") ref = { kind: "facade", id: key === "clad" ? "cladding" : "fins", component: key };
    else if (key === "col" || key === "beam") ref = { kind: "facade", id: key === "col" ? "columns" : "beams", component: key };
    else if (key === "infill") ref = { kind: "facade", id: "parkingWalls", component: key };
    else if (key === "pgate") ref = { kind: "facade", id: "parkingGate", component: rest[2] };
    else if (key === "carlift" || key === "lift") ref = { kind: "lift", id: key === "lift" ? rest[1] : "carlift", roomId: key === "lift" ? rest[1] : undefined };
    else if (key === "car") ref = { kind: "vehicle", id: `car${rest[2] ?? 0}@${rest[1]}`, roomId: rest[1] };
    else if (key === "furn") {
      const roomId = rest[1];
      const label = p.label ?? "";
      const hit = ITEMS.find(([re]) => re.test(label));
      const kind = hit?.[1] ?? "decor";
      ref = { kind: hit?.[2] === false ? "fixture" : "furniture", id: itemId(head, roomId, kind, p), component: label, roomId,
        movable: hit?.[2] ?? false };
    } else if (walls.has(key)) {
      const lining = (rest[1] ?? "").startsWith("lin");
      ref = { kind: "wall", id: key, component: lining ? "inside" : "body", roomId: lining ? p.roomId : undefined };
    } else if (openings.has(key)) {
      ref = { kind: "opening", id: key, component: openingComponent(p.label ?? ""), roomId: [...openings.get(key)!][0] };
    } else if (stairs.has(key)) {
      ref = { kind: "stair", id: key, component: stairComponent(p.label ?? rest.join(":")), roomId: key };
    } else if (/TerraceParapet/.test(key)) {
      ref = { kind: "parapet", id: "terrace", component: key };
    } else {
      ref = { kind: p.layer === "stair" ? "stair" : "facade", id: key ?? p.id };
    }
    p.ref = ref;
  }
}

/** What the user picked in the 3D view: the plan entity, the physical storey it was seen on (a repeated typical floor
 * has one source level and many storeys), and a label for the inspector. */
export interface SceneSelection {
  kind: TargetKind | "room";
  /** the entity id (wall id, opening id, room id, furniture item id ...) */
  id: string;
  component?: string;
  /** the physical storey clicked */
  storey: number;
  /** the plan floor it comes from */
  level: number;
  roomId?: string;
  /** the clicked part (one piece of the object) */
  partId?: string;
  material?: MaterialKey;
  movable?: boolean;
  label: string;
}

const KIND_WORDS: Record<string, string> = {
  wall: "Wall", opening: "Opening", floor: "Floor", skirting: "Skirting", wall_tile: "Wall tiles", ceiling: "Ceiling",
  stair: "Staircase", furniture: "Furniture", fixture: "Fixture", facade: "Facade", parapet: "Parapet", roof: "Roof",
  site: "Site", slab: "Floor slab", plinth: "Plinth", lift: "Lift", vehicle: "Car", context: "Street", room: "Room",
};

/** The frame and enclosure of a parking under a floor (structure.ts). */
const STRUCTURE_WORDS: Record<string, string> = { columns: "Columns", beams: "Beams", parkingWalls: "Parking walls", parkingGate: "Parking gate" };

/** The selection a clicked part stands for, seen on ``storey``. */
export function selectionOf(model: BuiltModel, plan: BuildingPlan, part: Part, storey: number): SceneSelection {
  const ref = part.ref ?? { kind: "facade" as TargetKind, id: part.id };
  const st = model.storeys.find((s) => s.storey === storey);
  const level = st?.level ?? 0;
  const fl = plan.floors.find((f) => f.level === level);
  const room = (id?: string) => (id ? fl?.rooms.find((r) => r.id === id) : undefined);
  let label = KIND_WORDS[ref.kind] ?? "Object";
  if (ref.kind === "opening") {
    const o = fl?.openings.find((x) => x.id === ref.id);
    const what = o?.kind === "main_door" ? "Main door" : o?.kind === "side_door" ? "Side door" : o?.kind === "window" ? "Window"
      : o?.kind === "ventilator" ? "Ventilator" : o?.kind === "opening" ? "Opening" : "Door";
    const where = o ? o.rooms.map((id) => room(id)?.name).filter(Boolean).join(" – ") : "";
    label = `${what}${ref.component && ref.component !== "surround" ? ` · ${ref.component}` : ""}${where ? ` (${where})` : ""}`;
  } else if (ref.kind === "wall") {
    const w = fl?.walls.find((x) => x.id === ref.id);
    const outer = w && w.kind !== "interior" && w.kind !== "party";
    const names = w ? w.rooms.map((id) => room(id)?.name).filter(Boolean) : [];
    label = `${outer ? (ref.component === "inside" ? "Outside wall, inside face" : "Outside wall") : "Inside wall"}${names.length ? ` · ${names.join(" / ")}` : ""}`;
  } else if (ref.kind === "floor" || ref.kind === "ceiling" || ref.kind === "skirting" || ref.kind === "wall_tile") {
    label = `${room(ref.roomId)?.name ?? "Room"} · ${KIND_WORDS[ref.kind].toLowerCase()}`;
  } else if (ref.kind === "furniture" || ref.kind === "fixture") {
    const kind = ref.id.split("@")[0].replace(/\d+$/, "");
    label = `${ITEM_WORDS[kind] ?? kind} · ${room(ref.roomId)?.name ?? ""}`.replace(/ · $/, "");
  } else if (ref.kind === "stair") {
    label = `Staircase · ${ref.component === "railing" ? "railing" : "steps"}`;
  } else if (ref.kind === "facade" && ref.id in STRUCTURE_WORDS) {
    label = STRUCTURE_WORDS[ref.id];
  }
  return {
    kind: ref.kind, id: ref.id, component: ref.component, storey, level, roomId: ref.roomId ?? part.roomId, partId: part.id,
    material: part.material, movable: ref.movable, label,
  };
}

export const ITEM_WORDS: Record<string, string> = {
  bed: "Bed", bedside: "Bedside table", bedsideLamp: "Bedside lamp", sofa: "Sofa", armchair: "Armchair", coffeeTable: "Coffee table",
  rug: "Rug", tv: "TV and console", featureWall: "Feature wall", floorLamp: "Floor lamp", dining: "Dining table and chairs",
  desk: "Desk", bookshelf: "Bookshelf", plant: "Plant", vase: "Vase", wallArt: "Wall art", bistroSet: "Bistro set",
  wardrobe: "Wardrobe", fridge: "Fridge", kitchen: "Kitchen counter", bathroom: "Bathroom fittings", pooja: "Pooja unit",
  washingMachine: "Washing machine", aircon: "Air conditioner", light: "Light fitting", curtains: "Curtains", decor: "Decor",
};

/** Every part of the object a selection stands for, on its storey's source parts. */
export function partsOfSelection(model: BuiltModel, sel: SceneSelection, wholeObject = true): Part[] {
  const st = model.storeys.find((s) => s.storey === sel.storey);
  const source = st?.source ?? sel.storey;
  if (sel.kind === "room") return model.parts.filter((p) => p.storey === source && p.ref?.kind === "floor" && p.ref.id === sel.id);
  return model.parts.filter((p) => {
    const r = p.ref;
    if (!r || r.kind !== sel.kind || r.id !== sel.id) return false;
    if (p.layer !== "roof" && p.layer !== "site" && p.layer !== "context" && p.storey !== source) return false;
    if (!wholeObject && sel.component && r.component !== sel.component) return false;
    if (sel.kind === "wall" && sel.component === "inside" && r.roomId !== sel.roomId) return false;
    return true;
  });
}
