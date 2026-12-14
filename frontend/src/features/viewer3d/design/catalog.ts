// The trusted finish catalogue: every material a user can choose (paints, tiles, stone, wood, metal, glass,
// fabric), the finish slots a theme fills (the main exterior walls, the bedroom floors, the internal doors ...) and the
// coordinated themes. Finishes are named only by their catalogue id, or by a custom paint colour written as
// "paint:#rrggbb" (optionally ":matte" / ":satin" / ":gloss"): never by a URL or a file path. The backend checks every
// saved design against the same ids (backend/app/design/catalog_ids.json, written by scripts/sync_design_catalog.mjs).

import type { TextureKey } from "../assets";
import catalog from "./catalog.json";

export type TokenCategory = "paint" | "tile" | "wood" | "stone" | "metal" | "glass" | "fabric" | "concrete" | "brick" | "terracotta";

export interface MaterialToken {
  id: string;
  label: string;
  category: TokenCategory;
  /** the plain colour, and the paint of a tinted scan */
  color: string;
  roughness: number;
  metalness?: number;
  /** the photo-scanned texture set it is dressed with (assets.json) */
  tex?: TextureKey;
  texColor?: string;
  normal?: number;
  plain?: boolean;
  turn?: boolean;
  opacity?: number;
  envMapIntensity?: number;
  tags: string[];
}

export interface FinishSlot {
  id: SlotId;
  label: string;
  area: "exterior" | "interior";
  /** the finish categories that make sense here (the picker offers these first) */
  categories: TokenCategory[];
}

export type SlotId =
  | "exteriorWall" | "exteriorAccent" | "exteriorTrim" | "cladding" | "plinth" | "roof" | "terraceFloor" | "parkingFloor" | "paving"
  | "compoundWall" | "mainDoor" | "windowFrame" | "glass" | "railing" | "interiorWall" | "featureWall" | "ceiling" | "livingFloor"
  | "bedroomFloor" | "kitchenFloor" | "bathroomFloor" | "bathroomWall" | "poojaFloor" | "stairFinish" | "internalDoor" | "doorFrame"
  | "handle" | "kitchenCounter" | "cabinetry" | "sofaFabric" | "bedFabric" | "curtain" | "rug" | "fixtureMetal";

export interface ThemeDefinition {
  id: string;
  name: string;
  description: string;
  tags: string[];
  /** the base style of everything no slot covers (the five original styles: plaster, warm, brick, concrete, traditional) */
  preset: "plaster" | "warm" | "brick" | "concrete" | "traditional";
  finishes: Partial<Record<SlotId, string>>;
  /** a few finish ids shown as the theme card's swatch strip */
  swatch: (string | null)[];
  /** the original style this theme reproduces */
  legacy?: string;
}

export const TOKENS: MaterialToken[] = catalog.tokens as MaterialToken[];
export const TOKEN_BY_ID: ReadonlyMap<string, MaterialToken> = new Map(TOKENS.map((t) => [t.id, t]));
export const SLOTS: FinishSlot[] = catalog.slots as FinishSlot[];
export const SLOT_BY_ID: ReadonlyMap<SlotId, FinishSlot> = new Map(SLOTS.map((s) => [s.id, s]));
export const THEMES: ThemeDefinition[] = catalog.themes as ThemeDefinition[];
export const THEME_BY_ID: ReadonlyMap<string, ThemeDefinition> = new Map(THEMES.map((t) => [t.id, t]));
/** the theme each of the five original style presets maps to */
export const LEGACY_THEME: Record<string, string> = Object.fromEntries(THEMES.filter((t) => t.legacy).map((t) => [t.legacy!, t.id]));

const PAINT = /^paint:#([0-9a-f]{6})(?::(matte|satin|gloss))?$/;

/** A finish id the catalogue knows, or a well-formed custom paint. */
export function isValidToken(id: unknown): id is string {
  return typeof id === "string" && (TOKEN_BY_ID.has(id) || PAINT.test(id));
}

export function isValidTheme(id: unknown): id is string {
  return typeof id === "string" && THEME_BY_ID.has(id);
}

/** A custom paint colour as a finish id. */
export function paintToken(hex: string, finish: "matte" | "satin" | "gloss" = "matte"): string {
  const h = hex.trim().toLowerCase().replace(/^#?/, "#");
  if (!/^#[0-9a-f]{6}$/.test(h)) throw new Error(`Not a colour: ${hex}`);
  return finish === "matte" ? `paint:${h}` : `paint:${h}:${finish}`;
}

/** The full specification of a finish id (a custom paint is plaster tinted to that colour). */
export function tokenOf(id: string): MaterialToken | null {
  const t = TOKEN_BY_ID.get(id);
  if (t) return t;
  const m = PAINT.exec(id);
  if (!m) return null;
  const roughness = m[2] === "gloss" ? 0.25 : m[2] === "satin" ? 0.55 : 0.92;
  return { id, label: `Custom paint #${m[1]}`, category: "paint", color: `#${m[1]}`, roughness, tex: "plaster", normal: 0.35, plain: true, tags: ["custom"] };
}

/** A short name for a finish id. */
export function tokenLabel(id: string | null | undefined): string {
  if (!id) return "Default";
  return tokenOf(id)?.label ?? id;
}
