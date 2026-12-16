// Icons for the kinds of object in the workspace (rooms, walls, doors and windows, surfaces, furniture ...), shared by
// the selection chip over the 3D view and the Selected tab's hierarchy.

import {
  AirVent, Archive, Armchair, ArrowUpDown, Bath, BedDouble, Blinds, BrickWall, Building2, Car, CookingPot, DoorOpen, Fence,
  Flame, Flower2, Footprints, Frame, Grid2x2, House, Image, Lamp, LayoutGrid, Library, Lightbulb, Monitor, PanelTop, Refrigerator,
  Sofa, Sprout, Square, Trees, Tv, Utensils, WashingMachine,
} from "lucide-react";
import type { ReactNode } from "react";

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
    case "roof": case "slab": return <House className={I} aria-hidden />;
    case "facade": case "plinth": return <Building2 className={I} aria-hidden />;
    case "site": case "context": return <Trees className={I} aria-hidden />;
    case "vehicle": return <Car className={I} aria-hidden />;
    case "lift": return <ArrowUpDown className={I} aria-hidden />;
    default: return <Fence className={I} aria-hidden />;
  }
}
