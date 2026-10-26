// Links between a plan's 2D page and its 3D page, keeping the version, the floor, the selected room and the
// generation job (for the "other options" list) as the user moves between them; and the demo plan both show.

import demo from "../../fixtures/demo.json";
import type { Candidate, PlanResponse } from "../../lib/types";

export interface PlanPlace {
  version?: number | null;
  level?: number | null;
  room?: string | null;
  job?: string | null;
}

function query(p: PlanPlace): string {
  const q = new URLSearchParams();
  if (p.version != null) q.set("version", String(p.version));
  if (p.level != null && p.level !== 0) q.set("level", String(p.level));
  if (p.room) q.set("room", p.room);
  if (p.job) q.set("job", p.job);
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** The 2D plan page (the demo has its own path). */
export function plan2dHref(planId: string, p: PlanPlace = {}): string {
  return `${planId === "demo" ? "/demo" : `/plans/${planId}`}${query(p)}`;
}

/** The 3D view page of the same plan. */
export function plan3dHref(planId: string, p: PlanPlace = {}): string {
  return `${planId === "demo" ? "/demo" : `/plans/${planId}`}/3d${query(p)}`;
}

/** Where a page opens: version, floor and room from its address. */
export function placeFrom(search: URLSearchParams): Required<Omit<PlanPlace, "job">> & { job: string | null } {
  const num = (k: string) => {
    const v = search.get(k);
    return v != null && v !== "" && Number.isFinite(Number(v)) ? Number(v) : null;
  };
  return { version: num("version"), level: num("level"), room: search.get("room"), job: search.get("job") };
}

/** The read-only demo plan, as the API would return it. */
export function demoPlanResponse(): PlanResponse {
  return {
    plan_id: "demo", version: 1, project_id: null, versions: [{ version: 1, created_at: "", note: "fixture" }],
    candidate: demo.candidate as unknown as Candidate, summary: demo.summary as unknown as PlanResponse["summary"],
  };
}
