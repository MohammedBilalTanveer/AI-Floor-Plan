// The objects of the building as the Selected tab lists them: each room of the floor in focus with its walls and
// surfaces, doors and windows, furniture, fixtures, lighting and decor, then the outside; and the icons for each kind
// of object, shared with the selection chip over the 3D view.

import {
  AirVent, Archive, Armchair, ArrowUpDown, Bath, BedDouble, Blinds, BrickWall, Building2, Car, CookingPot, DoorOpen, Fence,
  Flame, Flower2, Footprints, Frame, Grid2x2, House, Image, Lamp, LayoutGrid, Library, Lightbulb, Monitor, PanelTop, Refrigerator,
  Sofa, Sprout, Square, Trees, Tv, Utensils, WashingMachine,
} from "lucide-react";
import type { ReactNode } from "react";
import type { BuildingPlan } from "../../../lib/types";
import { ITEM_WORDS, type SceneSelection, selectionOf } from "../identity";
import type { BuiltModel, Part } from "../model";

const I = "h-3.5 w-3.5";

/** The icon of a furniture or fixture item, from its kind ("bed", "sofa", "light" ...). */
export function itemIcon(kind: string): ReactNode {
  switch (kind) {
    case "bed": return <BedDouble className={I} aria-hidden />;
    case "bedside": case "coffeeTable": case "bistroSet": return <Square className={I} aria-hidden />;
    case "sofa": return <Sofa className={I} aria-hidden />;
    case "armchair": return <Armchair className={I} aria-hidden />;
    case "dining": return <Utensils className={I} aria-hidden />;
    case "desk": return <Monitor className={I} aria-hidden />;
    case "bookshelf": return <Library className={I} aria-hidden />;
    case "tv": return <Tv className={I} aria-hidden />;
    case "rug": return <LayoutGrid className={I} aria-hidden />;
    case "plant": return <Sprout className={I} aria-hidden />;
    case "vase": case "decor": return <Flower2 className={I} aria-hidden />;
    case "wallArt": return <Image className={I} aria-hidden />;
    case "floorLamp": case "bedsideLamp": return <Lamp className={I} aria-hidden />;
    case "light": return <Lightbulb className={I} aria-hidden />;
    case "wardrobe": return <Archive className={I} aria-hidden />;
    case "fridge": return <Refrigerator className={I} aria-hidden />;
    case "kitchen": return <CookingPot className={I} aria-hidden />;
    case "bathroom": return <Bath className={I} aria-hidden />;
    case "pooja": return <Flame className={I} aria-hidden />;
    case "washingMachine": return <WashingMachine className={I} aria-hidden />;
    case "aircon": return <AirVent className={I} aria-hidden />;
    case "curtains": return <Blinds className={I} aria-hidden />;
    case "featureWall": return <Frame className={I} aria-hidden />;
    default: return <Square className={I} aria-hidden />;
  }
}

/** The kind of item a furniture id stands for ("sofa1@r3" → "sofa"). */
export const itemKind = (id: string) => id.split("@")[0].replace(/\d+$/, "");

/** The icon of a selection's kind (for furniture and fixtures, of the item). */
export function KIND_ICON(kind: string, id?: string): ReactNode {
  switch (kind) {
    case "room": return <Grid2x2 className={I} aria-hidden />;
    case "wall": case "parapet": return <BrickWall className={I} aria-hidden />;
    case "opening": return <DoorOpen className={I} aria-hidden />;
    case "floor": case "skirting": return <LayoutGrid className={I} aria-hidden />;
    case "ceiling": return <PanelTop className={I} aria-hidden />;
    case "wall_tile": return <Grid2x2 className={I} aria-hidden />;
    case "stair": return <Footprints className={I} aria-hidden />;
    case "furniture": case "fixture": return itemIcon(id ? itemKind(id) : "");
    case "fixture:light": return itemIcon("light");
    case "fixture:decor": return itemIcon("decor");
    case "roof": case "slab": return <House className={I} aria-hidden />;
    case "facade": case "plinth": return <Building2 className={I} aria-hidden />;
    case "site": case "context": return <Trees className={I} aria-hidden />;
    case "vehicle": return <Car className={I} aria-hidden />;
    case "lift": return <ArrowUpDown className={I} aria-hidden />;
    default: return <Fence className={I} aria-hidden />;
  }
}

// ---------------------------------------------------------------- the building's hierarchy (the Selected tab)

/** A row of the Selected tab's tree: a room, a group of its objects, or one object; ``selection`` where it can be
 * selected (the same selection a click in the 3D view makes, so the view and the tree agree). */
export interface TreeNode {
  key: string;
  label: string;
  /** a second line: a size, a count, where it is */
  detail?: string;
  /** the kind its icon shows */
  icon: { kind: string; id?: string };
  selection?: SceneSelection;
  /** a room row selects the room */
  roomId?: string;
  children?: TreeNode[];
  /** the label before it was numbered ("Plant" of "Plant 2") */
  base?: string;
}

/** A row's full name for assistive technology: the object with where it is ("Living Room · floor", "Plant 2 ·
 * Living Room"), where the row itself shows only the short name the tree around it makes clear. */
export function rowName(n: TreeNode): string {
  const full = n.selection?.label;
  if (!full) return n.label;
  const word = n.base ?? n.label;
  const at = full.toLowerCase().indexOf(word.toLowerCase());
  if (at < 0) return `${n.label} · ${full}`;
  const num = n.base ? n.label.slice(n.base.length) : "";
  return `${full.slice(0, at + word.length)}${num}${full.slice(at + word.length)}`;
}

const LIGHTING = new Set(["light", "bedsideLamp", "floorLamp"]);
const DECOR = new Set(["decor", "vase", "wallArt", "plant"]);
const CARDINAL: Record<string, string> = { N: "North", S: "South", E: "East", W: "West", north: "North", south: "South", east: "East", west: "West" };

const OPENING_WORDS: Record<string, string> = { main_door: "Main door", side_door: "Side door", window: "Window", ventilator: "Ventilator", opening: "Opening" };

/** Same labels in one list get a number ("Plant 1", "Plant 2"). */
function numbered(nodes: TreeNode[]): TreeNode[] {
  const count = new Map<string, number>();
  for (const n of nodes) count.set(n.label, (count.get(n.label) ?? 0) + 1);
  const seen = new Map<string, number>();
  return nodes.map((n) => {
    if ((count.get(n.label) ?? 0) < 2) return n;
    const i = (seen.get(n.label) ?? 0) + 1;
    seen.set(n.label, i);
    return { ...n, label: `${n.label} ${i}`, base: n.label };
  });
}

/** A group of a room's objects; three or more of one kind (four plants) gather under one row of that kind. */
function group(key: string, label: string, kind: string, items: TreeNode[]): TreeNode | null {
  if (!items.length) return null;
  const byLabel = new Map<string, TreeNode[]>();
  for (const n of items) byLabel.set(n.label, [...(byLabel.get(n.label) ?? []), n]);
  const children: TreeNode[] = [];
  for (const [name, list] of byLabel) {
    if (list.length > 2) children.push({ key: `${key}:${name}`, label: name, detail: `${list.length}`, icon: list[0].icon, children: numbered(list) });
    else children.push(...numbered(list));
  }
  return { key, label, detail: `${items.length}`, icon: { kind }, children };
}

const outsideWall = (dir: string) => (dir ? `${dir} outside wall` : "Outside wall");

/** The rooms of the storey in focus, each with its surfaces, doors and windows, furniture, fixtures, lighting and
 * decor; then the building's outside (outside walls, facade, roof, site), from the model's own parts. */
export function buildTree(model: BuiltModel, plan: BuildingPlan, storey: number, area: (m2: number) => string): TreeNode[] {
  const st = model.storeys.find((s) => s.storey === storey);
  if (!st) return [];
  const fl = plan.floors.find((f) => f.level === st.level);
  const roomName = (id: string) => fl?.rooms.find((r) => r.id === id)?.name ?? "";
  const wallOf = (id: string) => fl?.walls.find((w) => w.id === id);
  const isOuter = (id: string) => { const w = wallOf(id); return !!w && w.kind !== "interior" && w.kind !== "party"; };
  const first = new Map<string, Part>();
  for (const p of model.parts) {
    const r = p.ref;
    if (!r) continue;
    const outside = p.layer === "roof" || p.layer === "site" || r.kind === "facade" || r.kind === "plinth" || r.kind === "parapet" || r.kind === "roof";
    if (!outside && p.storey !== st.source) continue;
    if (r.kind === "context" || r.kind === "vehicle" || r.kind === "slab" || r.kind === "lift") continue;
    // one row per object (a wall's inside face once per room it faces)
    const k = `${r.kind}:${r.id}:${r.kind === "wall" ? `${r.component}:${r.roomId ?? ""}` : ""}`;
    if (!first.has(k)) first.set(k, p);
  }
  const sel = (p: Part) => selectionOf(model, plan, p, storey);
  const rooms = model.rooms.filter((r) => r.storey === storey && !["void", "shaft"].includes(r.type));
  const out: TreeNode[] = rooms.map((room) => {
    const surfaces: TreeNode[] = [];
    const openings: TreeNode[] = [];
    const furniture: TreeNode[] = [];
    const fixtures: TreeNode[] = [];
    const lighting: TreeNode[] = [];
    const decor: TreeNode[] = [];
    const listedWalls = new Set<string>();
    for (const p of first.values()) {
      const r = p.ref!;
      if ((r.kind === "floor" || r.kind === "ceiling" || r.kind === "skirting" || r.kind === "wall_tile") && r.roomId === room.id) {
        const words = { floor: "Floor", ceiling: "Ceiling", skirting: "Skirting", wall_tile: "Wall tiles" }[r.kind];
        surfaces.push({ key: `${r.kind}:${r.id}`, label: words, icon: { kind: r.kind }, selection: sel(p) });
      } else if (r.kind === "wall" && r.component === "inside" && r.roomId === room.id && !listedWalls.has(r.id)) {
        listedWalls.add(r.id);
        const w = wallOf(r.id);
        const others = (w?.rooms ?? []).filter((id) => id !== room.id).map(roomName).filter(Boolean);
        const label = isOuter(r.id) ? outsideWall(CARDINAL[w?.exterior_direction ?? ""] ?? "") : others.length ? `Wall to ${others.join(" and ")}` : "Inside wall";
        surfaces.push({ key: `wall:${r.id}:${room.id}`, label, icon: { kind: "wall" }, selection: sel(p) });
      } else if (r.kind === "opening") {
        const o = fl?.openings.find((x) => x.id === r.id);
        if (!o?.rooms.includes(room.id) || openings.some((n) => n.key === `opening:${r.id}`)) continue;
        const to = o.rooms.filter((id) => id !== room.id).map(roomName).filter(Boolean);
        openings.push({ key: `opening:${r.id}`, label: OPENING_WORDS[o.kind] ?? "Door", detail: to.length ? `to ${to.join(", ")}` : undefined,
          icon: { kind: "opening" }, selection: { ...sel(p), component: undefined } });
      } else if ((r.kind === "furniture" || r.kind === "fixture") && r.roomId === room.id) {
        const kind = itemKind(r.id);
        const node: TreeNode = { key: `${r.kind}:${r.id}`, label: ITEM_WORDS[kind] ?? "Decor", icon: { kind: r.kind, id: r.id }, selection: sel(p) };
        if (LIGHTING.has(kind)) lighting.push(node);
        else if (DECOR.has(kind)) decor.push(node);
        else if (r.kind === "fixture") fixtures.push(node);
        else furniture.push(node);
      } else if (r.kind === "stair" && r.roomId === room.id && r.component === "steps") {
        surfaces.push({ key: `stair:${r.id}`, label: "Stairs", icon: { kind: "stair" }, selection: sel(p) });
      }
    }
    // inside walls drawn without linings: listed once, under the first room they bound
    for (const p of first.values()) {
      const r = p.ref!;
      if (r.kind !== "wall" || r.component !== "body" || isOuter(r.id) || listedWalls.has(r.id)) continue;
      const w = wallOf(r.id);
      if (!w || w.rooms[0] !== room.id) continue;
      const others = w.rooms.filter((id) => id !== room.id).map(roomName).filter(Boolean);
      surfaces.push({ key: `wall:${r.id}`, label: others.length ? `Wall to ${others.join(" and ")}` : "Inside wall", icon: { kind: "wall" }, selection: sel(p) });
    }
    const kids = [
      group(`${room.id}:surfaces`, "Walls and surfaces", "wall", surfaces),
      group(`${room.id}:openings`, "Doors and windows", "opening", openings),
      group(`${room.id}:furniture`, "Furniture", "furniture", furniture),
      group(`${room.id}:fixtures`, "Fixtures", "fixture", fixtures),
      group(`${room.id}:lighting`, "Lighting", "fixture:light", lighting),
      group(`${room.id}:decor`, "Decor", "fixture:decor", decor),
    ].filter((n): n is TreeNode => !!n);
    return { key: `room:${room.id}`, label: room.name, detail: area(room.areaM2), icon: { kind: "room" }, roomId: room.id, children: kids };
  });
  // the outside of the building
  const walls: TreeNode[] = [];
  const rest: TreeNode[] = [];
  for (const p of first.values()) {
    const r = p.ref!;
    if (r.kind === "wall" && r.component === "body" && isOuter(r.id)) {
      walls.push({ key: `wall:${r.id}`, label: outsideWall(CARDINAL[wallOf(r.id)?.exterior_direction ?? ""] ?? ""), icon: { kind: "wall" }, selection: sel(p) });
    } else if (["facade", "plinth", "parapet", "roof", "site"].includes(r.kind)) {
      const s = sel(p);
      rest.push({ key: `${r.kind}:${r.id}`, label: s.label, icon: { kind: r.kind }, selection: s });
    }
  }
  const ext = [group("outside:walls", "Outside walls", "wall", walls), ...numbered(rest)].filter((n): n is TreeNode => !!n);
  if (ext.length) out.push({ key: "outside", label: "Outside and structure", icon: { kind: "facade" }, children: ext });
  return out;
}

/** The rows of a tree that match ``q`` (or sit inside a match), with the rows on the way to them. */
export function filterTree(nodes: TreeNode[], q: string): TreeNode[] {
  if (!q) return nodes;
  const s = q.toLowerCase();
  return nodes.flatMap((n) => {
    if (n.label.toLowerCase().includes(s) || n.detail?.toLowerCase().includes(s)) return [n];
    const kids = filterTree(n.children ?? [], q);
    return kids.length ? [{ ...n, children: kids }] : [];
  });
}

/** The keys of the rows on the way to the first row ``match`` accepts (to open them), or null. */
export function pathTo(nodes: TreeNode[], match: (n: TreeNode) => boolean, trail: string[] = []): string[] | null {
  for (const n of nodes) {
    if (match(n)) return trail;
    const hit = pathTo(n.children ?? [], match, [...trail, n.key]);
    if (hit) return hit;
  }
  return null;
}
