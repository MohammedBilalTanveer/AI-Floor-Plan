// The 3D view of a plan, on a page of its own. It shows the same plan version the 2D page showed, opens on
// the same floor and room, and "2D plan" goes back with the floor and room chosen here.

import { ArrowLeft, Box as BoxIcon, Map as MapIcon } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Badge, buttonCls, EmptyState, Skeleton } from "../../components/ui";
import { api, ApiError } from "../../lib/api";
import { formatArea, formatLength } from "../../lib/format";
import { HOUSE_TYPES } from "../../lib/houseTypes";
import type { HouseType, PlanResponse } from "../../lib/types";
import { demoPlanResponse, placeFrom, plan2dHref } from "./planLinks";

// three.js loads only on this page
const Live3DView = lazy(() => import("../viewer3d/Live3DView"));

export function Plan3DPage({ demoMode = false }: { demoMode?: boolean }) {
  const { planId: routeId } = useParams();
  const [search] = useSearchParams();
  const start = placeFrom(search);
  const planId = demoMode ? "demo" : routeId!;
  const [resp, setResp] = useState<PlanResponse | null>(demoMode ? demoPlanResponse() : null);
  const [error, setError] = useState<string | null>(null);
  const [level, setLevel] = useState(start.level ?? 0);
  const [selected, setSelected] = useState<string | null>(start.room);

  useEffect(() => {
    if (demoMode) return;
    let alive = true;
    api.plan(planId, start.version ?? undefined)
      .then((r) => alive && (setResp(r), setError(null)))
      .catch((e) => alive && setError(e instanceof ApiError ? e.message : "Could not load the plan."));
    return () => { alive = false; };
  }, [planId, start.version, demoMode]);

  const plan = resp?.candidate.plan;
  const floor = plan?.floors.find((f) => level >= f.level && level < f.level + (f.repeats ?? 1)) ?? plan?.floors[0];
  const room = selected ? floor?.rooms.find((r) => r.id === selected) ?? null : null;
  // back to the 2D sheet of the floor in view, with the room still selected when it is on that floor
  const back = plan2dHref(planId, { version: start.version ?? resp?.version, level: floor?.level ?? level, room: room?.id, job: start.job });
  if (error) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16">
        <EmptyState title="Can't open this plan" action={<Link className={buttonCls("secondary")} to={demoMode ? "/" : "/projects"}>Go to projects</Link>}>{error}</EmptyState>
      </div>
    );
  }
  if (!resp || !plan) return <div className="mx-auto max-w-7xl px-4 py-8"><Skeleton className="h-[75vh]" /></div>;

  const unit = plan.display_unit ?? "ft";

  return (
    <div className="flex h-[calc(100vh-4rem)] min-h-[520px] flex-col">
      <div className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-2.5">
          <div className="flex min-w-0 items-center gap-3">
            <Link to={back} className="rounded-md p-1.5 text-muted hover:bg-sunken hover:text-ink" aria-label="Back to the 2D plan">
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="truncate font-display text-lg">{plan.title}</h1>
                <Badge tone="accent"><span className="flex items-center gap-1"><BoxIcon className="h-3 w-3" /> 3D view</span></Badge>
                {plan.house_type && plan.house_type !== "independent" && (
                  <Badge tone="neutral">{HOUSE_TYPES[plan.house_type as HouseType]?.label ?? plan.house_type}</Badge>
                )}
                {demoMode && <Badge tone="warn">Demo fixture</Badge>}
              </div>
              <p className="text-xs text-muted">
                {resp.candidate.label} · version {resp.version}
                {room ? ` · ${room.name}, ${formatLength(room.clear.w, unit)} × ${formatLength(room.clear.h, unit)}, ${formatArea(room.clear_area_m2, unit)}` : ""}
              </p>
            </div>
          </div>
          <Link to={back} className={buttonCls("secondary", "sm")}><MapIcon className="h-4 w-4" /> 2D plan</Link>
        </div>
      </div>
      <div className="mx-auto min-h-0 w-full max-w-[1600px] flex-1 p-3">
        <Suspense fallback={<div className="flex h-full items-center justify-center rounded-xl border border-line text-sm text-muted">Loading the 3D viewer…</div>}>
          <Live3DView plan={plan} revision={resp.version} level={level} unit={unit} title={plan.title}
            onLevel={setLevel} selectedRoom={selected} onSelectRoom={(id, l) => { setLevel(l); setSelected(id); }} />
        </Suspense>
      </div>
    </div>
  );
}
