// Physically based materials for the semantic keys the geometry uses, dressed with photo-scanned texture sets
// (colour, normal and roughness maps; see assets.ts). One UV unit is one metre (see mesh.ts), so each set repeats
// at its real-world size. Textures arrive after the materials exist: until then, and in tests, each material shows
// its plain colour. A "tinted" scan (plaster, fabric) keeps only its pattern and takes the colour given here.

import * as THREE from "three";
import { loadTexture, TEXTURE_META, type TextureKey, type TextureMap } from "./assets";
import type { MaterialKey } from "./model";

export type Preset = "plaster" | "warm" | "brick" | "concrete" | "traditional";
/** Styles: the facade paint, its accent (cladding on one bay, the window boxes), the doors, and the feature walls
 * inside. The geometry is the same in every style. */
export const PRESETS: { value: Preset; label: string; hint: string }[] = [
  { value: "plaster", label: "Modern", hint: "White walls, grey stone, charcoal frames" },
  { value: "warm", label: "Warm contemporary", hint: "Sand walls, teak cladding, bronze tones" },
  { value: "brick", label: "Brick accent", hint: "Cream walls, exposed brick bay" },
  { value: "concrete", label: "Minimal", hint: "Concrete walls, oak slats" },
  { value: "traditional", label: "Traditional", hint: "Ochre walls, terracotta, carved teak" },
];

export interface Spec {
  /** the colour without textures, and the paint colour of a tinted scan */
  color: string;
  roughness: number;
  metalness?: number;
  tex?: TextureKey;
  /** a natural scan's colour is multiplied by this (default white: the photo's own colour) */
  texColor?: string;
  /** normal map strength */
  normal?: number;
  /** relief only: the scan's colour map is left out (evenly painted walls) */
  plain?: boolean;
  /** turns the scan a quarter (long wall tiles laid horizontally) */
  turn?: boolean;
  opacity?: number;
  side?: THREE.Side;
  envMapIntensity?: number;
}

const BASE: Record<MaterialKey, Spec> = {
  plaster_exterior: { color: "#e0d6c6", roughness: 0.9, tex: "plaster", normal: 0.6, plain: true },
  plaster_interior: { color: "#ece8e1", roughness: 0.92, tex: "plaster", normal: 0.35, plain: true },
  plaster_band: { color: "#cbbfac", roughness: 0.88, tex: "plaster", normal: 0.6, plain: true },
  concrete_neutral: { color: "#a9a7a2", roughness: 0.9, tex: "concrete", texColor: "#d6d4cf" },
  stone_plinth: { color: "#5f5b57", roughness: 0.6, tex: "granite_dark" },
  tile_neutral: { color: "#e1dfdb", roughness: 0.22, tex: "vitrified" },
  tile_large: { color: "#ddd2bf", roughness: 0.2, tex: "vitrified" },
  tile_small: { color: "#c9c3b8", roughness: 0.45, tex: "bath_floor" },
  tile_wall: { color: "#eeeeea", roughness: 0.15, tex: "bath_wall", turn: true },
  wood_floor_light: { color: "#b98f62", roughness: 0.5, tex: "laminate" },
  stone_floor: { color: "#8f8b86", roughness: 0.45, tex: "granite_grey" },
  terracotta_tile: { color: "#b8775a", roughness: 0.7, tex: "terracotta" },
  paving: { color: "#a39d93", roughness: 0.85, tex: "pavers" },
  grass: { color: "#6d8048", roughness: 0.95, tex: "grass", texColor: "#a9c784" },
  asphalt: { color: "#55575a", roughness: 0.95, tex: "asphalt" },
  ceiling_white: { color: "#f3f1ed", roughness: 0.95, tex: "plaster", normal: 0.2, plain: true },
  roof_concrete: { color: "#b9b4ab", roughness: 0.92, tex: "concrete" },
  timber_door: { color: "#9a6e45", roughness: 0.5, tex: "teak" },
  timber_main_door: { color: "#5b3b25", roughness: 0.45, tex: "walnut" },
  door_frame: { color: "#6c4c33", roughness: 0.5, tex: "walnut", texColor: "#b8a898" },
  steel_lift: { color: "#9aa0a6", roughness: 0.3, metalness: 0.9 },
  aluminium_dark: { color: "#33363a", roughness: 0.4, metalness: 0.7 },
  clear_glass: { color: "#8fa9b3", roughness: 0.03, metalness: 0.5, opacity: 0.35, side: THREE.DoubleSide, envMapIntensity: 1.6 },
  frosted_glass: { color: "#e3ebee", roughness: 0.55, opacity: 0.75, side: THREE.DoubleSide },
  sill_stone: { color: "#4f4c49", roughness: 0.4, tex: "granite_dark" },
  fabric_sofa: { color: "#8b8378", roughness: 0.95, tex: "linen", normal: 0.8 },
  fabric_bed: { color: "#8fa0ad", roughness: 0.95, tex: "cotton", normal: 0.6 },
  linen: { color: "#f3f0ea", roughness: 0.95, tex: "linen", normal: 0.5 },
  wood_furniture: { color: "#94704d", roughness: 0.5, tex: "oak" },
  counter_stone: { color: "#2e2c2b", roughness: 0.18, tex: "granite_dark", texColor: "#9a9a9a", envMapIntensity: 1.3 },
  ceramic_white: { color: "#f5f5f2", roughness: 0.12, envMapIntensity: 1.2 },
  appliance: { color: "#2f3133", roughness: 0.35, metalness: 0.4 },
  car_body: { color: "#7a8c99", roughness: 0.22, metalness: 0.75, envMapIntensity: 1.4 },
  car_glass: { color: "#1c2328", roughness: 0.05, metalness: 0.6, envMapIntensity: 1.5 },
  tyre: { color: "#1d1d1d", roughness: 0.9 },
  lacquer: { color: "#e6e1d8", roughness: 0.35 },
  steel: { color: "#c3c7cb", roughness: 0.28, metalness: 1, envMapIntensity: 1.2 },
  mirror: { color: "#ffffff", roughness: 0.02, metalness: 1, envMapIntensity: 1.3 },
  screen: { color: "#0c0d10", roughness: 0.12, metalness: 0.3 },
  light_panel: { color: "#ffffff", roughness: 0.6 },
  rug: { color: "#8a7766", roughness: 1, tex: "cotton", normal: 1 },
  leaf: { color: "#41632c", roughness: 0.85, tex: "grass", normal: 1.6, texColor: "#8fb276" },
  bark: { color: "#4e3f33", roughness: 0.9, tex: "walnut", texColor: "#7d6a5a" },
  tank: { color: "#1e1f20", roughness: 0.55 },
  curtain: { color: "#cbbca4", roughness: 0.95, tex: "linen", normal: 0.8 },
  field: { color: "#77804f", roughness: 1 },
  cladding: { color: "#9a958e", roughness: 0.55, tex: "granite_grey", texColor: "#ebe7e1", normal: 1.2 },
  plaster_accent: { color: "#4a4d52", roughness: 0.85, tex: "plaster", normal: 0.5, plain: true },
  accent_wall: { color: "#7d8b86", roughness: 0.9, tex: "plaster", normal: 0.3, plain: true },
  wood_slat: { color: "#8a6440", roughness: 0.5, tex: "teak" },
  led_strip: { color: "#fff4e2", roughness: 0.6 },
  lamp_shade: { color: "#efe6d6", roughness: 0.95, tex: "linen", normal: 0.4 },
  rail_glass: { color: "#a9c1c8", roughness: 0.04, metalness: 0.3, opacity: 0.28, side: THREE.DoubleSide, envMapIntensity: 1.5 },
  neighbour_a: { color: "#e4d9bf", roughness: 0.9, tex: "plaster", normal: 0.5, plain: true },
  neighbour_b: { color: "#d3d6d2", roughness: 0.9, tex: "plaster", normal: 0.5, plain: true },
  neighbour_c: { color: "#e2c7b5", roughness: 0.9, tex: "plaster", normal: 0.5, plain: true },
  neighbour_window: { color: "#3a4650", roughness: 0.15, metalness: 0.4, envMapIntensity: 1.2 },
  road_marking: { color: "#f2f0ea", roughness: 0.8 },
};

/** How a style changes the facade, its accent, the joinery and the feature walls. */
const PRESET_CHANGES: Record<Preset, Partial<Record<MaterialKey, Partial<Spec>>>> = {
  plaster: {},
  warm: {
    plaster_exterior: { color: "#e2d3bd" }, plaster_band: { color: "#b9a88f" },
    timber_main_door: { texColor: "#d9b28c" }, door_frame: { texColor: "#d0b090" },
    cladding: { color: "#8a6440", tex: "teak", texColor: "#e8c9a6", roughness: 0.5, normal: 1 },
    plaster_accent: { color: "#7a5a3e" }, accent_wall: { color: "#b98f6a" }, aluminium_dark: { color: "#4a3a2c" },
  },
  brick: {
    plaster_exterior: { color: "#ece4d6" }, plaster_band: { color: "#d8cfc0" },
    cladding: { color: "#a8705a", tex: "brick", texColor: "#ffffff", roughness: 0.85, normal: 1 },
    plaster_accent: { color: "#7b4a38" }, accent_wall: { color: "#a8705a", tex: "brick", plain: false, texColor: "#e8d8d0", normal: 0.8 },
  },
  concrete: {
    plaster_exterior: { color: "#b6b3ad", tex: "concrete", texColor: "#e2e0dc" },
    plaster_band: { color: "#8b6a4a", tex: "oak", texColor: "#ffffff" },
    timber_main_door: { tex: "oak", texColor: "#c8a27c" }, aluminium_dark: { color: "#25272a" },
    cladding: { color: "#9c7650", tex: "oak", texColor: "#ffffff", roughness: 0.5, normal: 1 },
    plaster_accent: { color: "#2b2c2e" }, accent_wall: { color: "#a9a7a2", tex: "concrete", plain: false, texColor: "#e0ded9" },
    wood_slat: { tex: "oak", texColor: "#ffffff" },
  },
  traditional: {
    plaster_exterior: { color: "#e3b878" }, plaster_band: { color: "#f1e6d2" },
    timber_main_door: { tex: "teak", texColor: "#9a6a44" }, door_frame: { tex: "teak", texColor: "#8a5e3c" },
    cladding: { color: "#b8775a", tex: "terracotta", texColor: "#ffffff", roughness: 0.75, normal: 1 },
    plaster_accent: { color: "#f3ebdc" }, accent_wall: { color: "#c9874f" }, aluminium_dark: { color: "#3a2e26" },
    stone_plinth: { color: "#6b5546", tex: "granite_dark", texColor: "#c8a890" },
  },
};

/** The colour a scan is multiplied by: the paint over the scan's mean colour for a tinted one, so a plaster scan
 * keeps its pattern and takes any colour; else the scan's own colours. */
function scanColor(s: Spec, key: TextureKey): THREE.Color {
  const meta = TEXTURE_META[key];
  if (!meta.tint) return new THREE.Color(s.texColor ?? "#ffffff");
  const c = new THREE.Color(s.color);
  const m = meta.mean;
  return new THREE.Color(Math.min(4, c.r / Math.max(m[0], 0.02)), Math.min(4, c.g / Math.max(m[1], 0.02)), Math.min(4, c.b / Math.max(m[2], 0.02)));
}

/** Texture scale (1: the scan's real size; 2: twice as large) and turn in degrees, for one finish's variant. */
export interface UvAdjust { scale?: number; rotation?: number }

/** A textured material's maps at both levels of detail, and which it shows (see ``setTextureDetail``). */
interface TexState {
  key: TextureKey;
  hd: boolean;
  /** the anisotropic filtering its maps are sampled at (Realistic raises it) */
  aniso: number;
  std: Partial<Record<TextureMap, THREE.Texture>>;
  fine: Partial<Record<TextureMap, THREE.Texture>>;
  /** the detailed tier has been asked for (it loads the first time Realistic shows the material) */
  fineAsked: boolean;
  own: (t: THREE.Texture) => THREE.Texture;
  plain: boolean;
}

const SLOT = { diff: "map", nor: "normalMap", rough: "roughnessMap", ao: "aoMap" } as const;
const MAPS: TextureMap[] = ["diff", "nor", "rough", "ao"];

/** Put the maps of the level shown on the material (the detailed one where it has loaded, else the standard one). */
function showMaps(m: THREE.MeshStandardMaterial) {
  const st = m.userData.tex as TexState;
  let changed = false;
  for (const map of MAPS) {
    if (map === "diff" && st.plain) continue;
    const t = (st.hd ? st.fine[map] : undefined) ?? (map === "ao" ? undefined : st.std[map]) ?? null;
    if (t && t.anisotropy !== st.aniso) {
      t.anisotropy = st.aniso;
      t.needsUpdate = true;
    }
    if (m[SLOT[map]] !== t) {
      m[SLOT[map]] = t;
      changed = true;
    }
  }
  if (changed) m.needsUpdate = true;
}

function dress(m: THREE.MeshStandardMaterial, s: Spec, uv: UvAdjust = {}) {
  const key = s.tex!;
  const meta = TEXTURE_META[key];
  if (!meta) return;
  const scale = uv.scale && uv.scale > 0 ? uv.scale : 1;
  const repeat = new THREE.Vector2(1 / (meta.size[0] * scale), 1 / (meta.size[1] * scale));
  const turn = (s.turn ? Math.PI / 2 : 0) + ((uv.rotation ?? 0) * Math.PI) / 180;
  // each material takes its own copy (its own repeat and turn) of the shared, cached image
  const own = (t: THREE.Texture) => {
    const c = t.clone();
    c.repeat.copy(repeat);
    c.rotation = turn;
    c.needsUpdate = true;
    return c;
  };
  const st: TexState = { key, hd: false, aniso: 8, std: {}, fine: {}, fineAsked: false, own, plain: !!s.plain };
  m.userData.tex = st;
  // (a material disposed before its maps arrive just takes them: it holds no GPU memory until drawn again)
  if (!s.plain) loadTexture(key, "diff")?.then((t) => {
    st.std.diff = own(t);
    m.color.copy(scanColor(s, key));
    showMaps(m);
  }, () => undefined);
  loadTexture(key, "nor")?.then((t) => {
    st.std.nor = own(t);
    m.normalScale.set(s.normal ?? 1, s.normal ?? 1);
    showMaps(m);
  }, () => undefined);
  loadTexture(key, "rough")?.then((t) => {
    st.std.rough = own(t);
    // the map gives the variation around the material's own roughness (the scan's mean is about one half)
    m.roughness = Math.min(1, s.roughness * 1.6);
    showMaps(m);
  }, () => undefined);
}

/** Show a material's detailed maps (``hd``: the 2k tier, with ambient occlusion; loaded the first time it is asked
 * for) or its standard ones, sampled at ``aniso``. A material without a texture set, or a set without the detailed
 * tier, keeps its standard maps. Safe to call again; switching back is immediate. */
export function setTextureDetail(m: THREE.MeshStandardMaterial, hd: boolean, aniso: number): void {
  const st = m.userData.tex as TexState | undefined;
  if (!st) return;
  st.hd = hd;
  st.aniso = aniso;
  if (hd && !st.fineAsked) {
    st.fineAsked = true;
    for (const map of MAPS) {
      if (map === "diff" && st.plain) continue;
      loadTexture(st.key, map, true)?.then((t) => {
        st.fine[map] = st.own(t);
        showMaps(m);
      }, () => undefined);
    }
  }
  showMaps(m);
}

/** Every texture a material owns (both levels), for disposal. */
function ownedTextures(m: THREE.MeshStandardMaterial): THREE.Texture[] {
  const st = m.userData.tex as TexState | undefined;
  const out = new Set<THREE.Texture>([m.map, m.normalMap, m.roughnessMap, m.aoMap].filter((t): t is THREE.Texture => !!t));
  if (st) for (const t of [...Object.values(st.std), ...Object.values(st.fine)]) if (t) out.add(t);
  return [...out];
}

/** A physical material for a specification (and its texture variant), named ``name``. */
export function materialFromSpec(name: string, s: Spec, uv: UvAdjust = {}): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial({
    color: new THREE.Color(s.color), roughness: s.roughness, metalness: s.metalness ?? 0,
    transparent: s.opacity !== undefined, opacity: s.opacity ?? 1, side: s.side ?? THREE.FrontSide,
    depthWrite: s.opacity === undefined, envMapIntensity: s.envMapIntensity ?? 1,
  });
  m.name = name;
  if (s.tex) dress(m, s, uv);
  return m;
}

/** A base material's specification (the original look of a surface no design finish covers), for swatches. */
export function baseSpec(key: MaterialKey): Spec | undefined {
  return BASE[key];
}

/** One material set per preset; shared by every mesh (dispose with `disposeMaterials`). */
export function makeMaterials(preset: Preset): Record<MaterialKey, THREE.MeshStandardMaterial> {
  const out = {} as Record<MaterialKey, THREE.MeshStandardMaterial>;
  for (const key of Object.keys(BASE) as MaterialKey[]) {
    out[key] = materialFromSpec(key, { ...BASE[key], ...(PRESET_CHANGES[preset][key] ?? {}) });
  }
  return out;
}

export function disposeMaterials(ms: Record<string, THREE.MeshStandardMaterial>) {
  for (const m of Object.values(ms)) {
    for (const t of ownedTextures(m)) t.dispose();
    m.dispose();
  }
}

/** The lamps at a time of day (``lamps``: 0 by day, about 0.5 at dusk, 1 at night, see daylight.ts): ceilings,
 * light panels, cove strips and shades glow warmer and brighter as it gets dark, and lit rooms show through the
 * glass. By day the lights are on softly. */
export function applyLighting(ms: Record<MaterialKey, THREE.MeshStandardMaterial>, lamps: number) {
  const warm = new THREE.Color("#ffe6c4");
  const lerp = (a: number, b: number) => a + (b - a) * lamps;
  const tone = (day: string, night: string) => new THREE.Color(day).lerp(new THREE.Color(night), lamps);
  // ceilings get a little of the light the floor and walls would bounce up (no global illumination in real time)
  ms.ceiling_white.emissive.copy(tone("#f2eee8", "#ffd9a8"));
  ms.ceiling_white.emissiveIntensity = lerp(0.1, 0.4);
  ms.light_panel.emissive.copy(tone("#fffaf0", "#ffe6c4"));
  ms.light_panel.emissiveIntensity = lerp(1.2, 3.2);
  ms.led_strip.emissive.copy(warm);
  ms.led_strip.emissiveIntensity = lerp(0.8, 4);
  ms.lamp_shade.emissive.copy(warm);
  ms.lamp_shade.emissiveIntensity = lerp(0.05, 1.4);
  // the neighbours' windows: dark glass by day, lit rooms at dusk
  ms.neighbour_window.emissive.set("#ffcf8f");
  ms.neighbour_window.emissiveIntensity = 0.9 * lamps;
  // lit rooms behind the glass at dusk and at night
  for (const [key, power, opacity] of [["frosted_glass", 0.7, 0.85], ["clear_glass", 0.8, 0.55]] as const) {
    ms[key].emissive.set(lamps > 0.05 ? "#ffcf8f" : "#000000");
    ms[key].emissiveIntensity = power * lamps;
    ms[key].opacity = lerp(BASE[key].opacity!, opacity);
  }
}
