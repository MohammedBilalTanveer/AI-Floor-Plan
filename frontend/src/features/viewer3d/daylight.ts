// Time of day: where the sun stands and how the scene is lit at a clock hour. The sun follows its path across
// the sky over a plot in India (about 20° N, the equinox: up in the east, high in the south at noon, down in the
// west), so the shadows on the plan's real orientation are the ones the house will have. Pure numbers: the
// scene, the materials and the photo renderer all read them from here.

export type SkyKey = "day" | "evening";

export interface Daylight {
  hour: number;
  /** toward the sun (scene axes: X east, Y up, Z south), unit length */
  sun: [number, number, number];
  /** degrees above the horizon (negative after sunset) */
  elevation: number;
  sunIntensity: number;
  sunColor: string;
  /** the photographed sky to light the scene with, and how strongly */
  sky: SkyKey;
  envIntensity: number;
  backgroundIntensity: number;
  hemiSky: string;
  hemiGround: string;
  hemiIntensity: number;
  /** the fallback sky colour (before the photo arrives) and the haze */
  skyColor: string;
  /** 0 by day, about 0.5 at dusk, 1 at night: how bright the lamps, the lit windows and the cove lights are */
  lamps: number;
}

/** The slider's range and the named times beside it. */
export const HOURS: [number, number] = [6, 21];
export const TIMES: { label: string; hour: number }[] = [
  { label: "Morning", hour: 8 },
  { label: "Noon", hour: 12 },
  { label: "Afternoon", hour: 15.5 },
  { label: "Sunset", hour: 17.75 },
  { label: "Night", hour: 20 },
];
export const DEFAULT_HOUR = 10.5;

const LATITUDE = (20 * Math.PI) / 180;
const DECLINATION = (8 * Math.PI) / 180; // a little after the equinox: the noon sun a touch north of overhead's south

const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));
const smooth = (a: number, b: number, v: number) => {
  const t = clamp((v - a) / (b - a), 0, 1);
  return t * t * (3 - 2 * t);
};

function mix(a: string, b: string, t: number): string {
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
  const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return `#${pa.map((v, i) => Math.round(v + (pb[i] - v) * t).toString(16).padStart(2, "0")).join("")}`;
}

/** Toward the sun at a solar hour: east +X, up +Y, south +Z. */
export function sunAt(hour: number): [number, number, number] {
  const H = ((hour - 12) * 15 * Math.PI) / 180;
  const [sd, cd] = [Math.sin(DECLINATION), Math.cos(DECLINATION)];
  const [sl, cl] = [Math.sin(LATITUDE), Math.cos(LATITUDE)];
  const east = -cd * Math.sin(H);
  const north = sd * cl - cd * Math.cos(H) * sl;
  const up = sd * sl + cd * Math.cos(H) * cl;
  const n = Math.hypot(east, north, up);
  return [east / n, up / n, -north / n];
}

export function daylight(hour: number): Daylight {
  const h = clamp(hour, HOURS[0], HOURS[1]);
  const raw = sunAt(h);
  const elevation = (Math.asin(raw[1]) * 180) / Math.PI;
  // low sun is warm and weak; after sunset the "sun" is the moon, high and faint, so night still has shadows
  const day = smooth(-2, 20, elevation);
  const golden = 1 - smooth(4, 22, elevation);
  const night = 1 - smooth(-6, 1, elevation);
  const sun: [number, number, number] = night > 0.5 ? [0.35, 0.85, -0.4] : [raw[0], Math.max(raw[1], 0.06), raw[2]];
  const n = Math.hypot(...sun);
  const lamps = clamp(0.5 * smooth(14, 0, elevation) + 0.5 * night, 0, 1);
  return {
    hour: h,
    sun: [sun[0] / n, sun[1] / n, sun[2] / n],
    elevation,
    sunIntensity: night > 0.5 ? 0.18 : 0.9 + 1.7 * day,
    sunColor: night > 0.5 ? "#9fb4e0" : mix("#fff2df", "#ffb27a", golden),
    sky: elevation > 9 ? "day" : "evening",
    envIntensity: 0.06 + 0.69 * smooth(-6, 12, elevation),
    backgroundIntensity: 0.12 + 0.88 * smooth(-7, 3, elevation),
    hemiSky: mix(mix("#e8f0f7", "#9aa8cc", golden), "#26304a", night),
    hemiGround: mix(mix("#8f877a", "#4a4540", golden), "#14161c", night),
    hemiIntensity: 0.12 + 0.33 * day + 0.3 * golden * (1 - night),
    skyColor: mix(mix("#dfe6ec", "#6f7b96", golden), "#151b2c", night),
    lamps,
  };
}

/** "7:30 am", "12:00 pm" */
export function clockLabel(hour: number): string {
  const total = Math.round(hour * 4) * 15;
  const [hh, mm] = [Math.floor(total / 60) % 24, total % 60];
  return `${((hh + 11) % 12) + 1}:${String(mm).padStart(2, "0")} ${hh < 12 ? "am" : "pm"}`;
}
