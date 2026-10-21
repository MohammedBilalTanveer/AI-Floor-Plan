import type { Unit } from "./types";

const MM_PER_IN = 25.4;
export const FT2_PER_M2 = 10.763910416709722;

export function formatLength(mm: number, unit: Unit): string {
  if (unit === "ft") {
    const halfInches = Math.round((mm / MM_PER_IN) * 2);
    const feet = Math.floor(halfInches / 24);
    const inches = (halfInches - feet * 24) / 2;
    const whole = Math.floor(inches);
    return `${feet}'-${whole}${inches !== whole ? "½" : ""}"`;
  }
  return `${(mm / 1000).toFixed(2)} m`;
}

export function formatArea(m2: number, unit: Unit): string {
  return unit === "ft" ? `${Math.round(m2 * FT2_PER_M2).toLocaleString()} sq ft` : `${m2.toFixed(1)} m²`;
}

export function toMm(value: number, unit: Unit): number {
  return unit === "ft" ? value * 304.8 : value * 1000;
}

export function plotArea(width: number | null, length: number | null, unit: Unit | null): string | null {
  if (!width || !length || !unit) return null;
  const a = width * length;
  return unit === "ft" ? `${a.toLocaleString()} sq ft (${(a / FT2_PER_M2).toFixed(1)} m²)` : `${a.toFixed(1)} m² (${Math.round(a * FT2_PER_M2).toLocaleString()} sq ft)`;
}

export function relativeTime(iso: string): string {
  const d = new Date(iso).getTime();
  const s = Math.round((Date.now() - d) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

export const ROOM_LABELS: Record<string, string> = {
  living: "Living room",
  dining: "Dining",
  kitchen: "Kitchen",
  bedroom: "Bedroom",
  bathroom: "Bathroom",
  staircase: "Staircase",
  parking: "Car parking",
  pooja: "Pooja room",
  utility: "Utility",
  study: "Study",
  store: "Store",
  family_lounge: "Family lounge",
  lobby: "Lobby",
  passage: "Passage",
  terrace: "Open terrace",
};

export const ZONE_NAMES: Record<string, string> = {
  N: "North", S: "South", E: "East", W: "West", NE: "North-east", NW: "North-west", SE: "South-east", SW: "South-west", C: "Centre",
};

export const STAGE_LABELS: Record<string, string> = {
  validating_requirements: "Checking completeness",
  generating_candidates: "Generating candidate layouts",
  validating_candidates: "Validating geometry",
  scoring: "Scoring preferences",
  rendering: "Rendering drawings",
};

export function uid(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}
