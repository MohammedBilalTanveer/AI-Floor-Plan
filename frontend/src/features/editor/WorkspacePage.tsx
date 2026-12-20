import {
  ArrowLeft, Box as BoxIcon, Download, Eye, EyeOff, Info, Maximize2, Minimize2, Minus, Plus, Redo2, Undo2,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import demo from "../../fixtures/demo.json";
import { api, ApiError } from "../../lib/api";
import { HOUSE_TYPES } from "../../lib/houseTypes";
import { formatArea, formatLength, ROOM_LABELS, ZONE_NAMES } from "../../lib/format";
import type { ApartmentSummary, Candidate, Direction, EditCommand, HouseType, PlanResponse, RoomGeometry, Unit } from "../../lib/types";
import { useJob } from "../../lib/useJob";
import { PlanViewer, type LayerKey } from "../../components/floor-plan/PlanViewer";
import { ScorePanel, ValidationPanel, VastuPanel } from "../../components/validation/Panels";
import { Alert, Badge, Button, buttonCls, cx, EmptyState, Input, Segmented, Select, Skeleton, useToast } from "../../components/ui";
import { ExportDialog } from "../exports/ExportDialog";
import { FreePlacementBadge, isFreePlacement } from "../generation/FreePlacement";
import { demoPlanResponse, placeFrom, plan3dHref } from "./planLinks";

const LAYERS: { key: LayerKey; label: string }[] = [
  { key: "DIMENSION", label: "Dimensions" },
  { key: "ROOM_LABEL", label: "Room labels" },
  { key: "ROOMS", label: "Room fills" },
  { key: "OPENINGS", label: "Doors & windows" },
  { key: "STAIR", label: "Stair" },
  { key: "FURNITURE", label: "Furniture" },
  { key: "SITE", label: "Plot & setbacks" },
  { key: "ANNOTATION", label: "Compass (N/E/S/W) & road" },
];

type Tab = "properties" | "validation" | "vastu" | "score";

export function WorkspacePage({ demoMode = false }: { demoMode?: boolean }) {
  const { planId: routeId } = useParams();
  const [search] = useSearchParams();
  const toast = useToast();
  const jobId = search.get("job") ?? undefined;
  const { job } = useJob(demoMode ? undefined : jobId);
  // coming back from the 3D page: the same version, floor and room
  const [start] = useState(() => placeFrom(search));

  const [resp, setResp] = useState<PlanResponse | null>(demoMode ? demoPlanResponse() : null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [version, setVersion] = useState<number | null>(demoMode ? 1 : start.version);
  const [level, setLevel] = useState(start.level ?? 0);
  const [svg, setSvg] = useState<string | null>(demoMode ? (demo.svgs as Record<string, string>)[String(start.level ?? 0)] ?? null : null);
  const [svgError, setSvgError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(start.room);
  const [hidden, setHidden] = useState<LayerKey[]>([]);
  const [zones, setZones] = useState(false);
  const [tab, setTab] = useState<Tab>("properties");
  const [busy, setBusy] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [maximized, setMaximized] = useState(false);
  const planId = demoMode ? "demo" : routeId!;

  useEffect(() => {
    if (!maximized) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMaximized(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [maximized]);

  // load plan (latest, then by version)
  useEffect(() => {
    if (demoMode) return;
    let alive = true;
    api.plan(planId, version ?? undefined)
      .then((r) => { if (alive) { setResp(r); setLoadError(null); if (version == null) setVersion(r.version); } })
      .catch((e) => alive && setLoadError(e instanceof ApiError ? e.message : "Could not load the plan."));
    return () => { alive = false; };
  }, [planId, version, demoMode]);

  // load drawing for the floor / version
  useEffect(() => {
    if (demoMode) {
      setSvg((demo.svgs as Record<string, string>)[String(level)] ?? null);
      return;
    }
    if (version == null) return;
    let alive = true;
    setSvgError(null);
    api.planSvg(planId, level, version, zones)
      .then((s) => alive && setSvg(s))
      .catch((e) => alive && setSvgError(e instanceof ApiError ? e.message : "Could not load the drawing."));
    return () => { alive = false; };
  }, [planId, level, version, zones, demoMode]);

  const cand = resp?.candidate;
  const plan = cand?.plan;
  const floor = plan?.floors.find((f) => f.level === level) ?? plan?.floors[0];
  const room = floor?.rooms.find((r) => r.id === selected) ?? null;
  const unit = plan?.display_unit ?? "ft";
  const maxVersion = resp ? Math.max(...resp.versions.map((v) => v.version)) : 1;

  const focus = useCallback((ids: string[], lvl: number | null) => {
    if (lvl != null) setLevel(lvl);
    const target = plan?.floors.flatMap((f) => f.rooms).find((r) => ids.includes(r.id));
    if (target) {
      setLevel(target.level);
      setSelected(target.id);
      setTab("properties");
    }
  }, [plan]);

  const runEdit = async (cmd: EditCommand, optimistic?: (c: Candidate) => Candidate) => {
    if (demoMode || !resp || version == null) return;
    const prev = resp;
    if (optimistic) setResp({ ...resp, candidate: optimistic(structuredClone(resp.candidate)) });
    setBusy(true);
    try {
      const r = await api.edit(planId, version, cmd);
      setResp(r);
      setVersion(r.version);
      toast({ tone: "ok", text: `Saved as version ${r.version}` });
    } catch (e) {
      setResp(prev); // roll back optimistic change
      const details = e instanceof ApiError && Array.isArray(e.details) ? (e.details as any[]).map((d) => d.message).filter(Boolean) : [];
      toast({ tone: "bad", text: `${e instanceof ApiError ? e.message : "Edit failed."}${details.length ? ` ${details.slice(0, 2).join(" ")}` : ""}` });
    } finally {
      setBusy(false);
    }
  };

  const step = unit === "ft" ? 76.2 : 100;

  if (loadError) {
    return <div className="mx-auto max-w-3xl px-4 py-16"><EmptyState title="Can't open this plan" action={<Link className={buttonCls("secondary")} to="/projects">Go to projects</Link>}>{loadError}</EmptyState></div>;
  }
  if (!resp || !plan || !floor) return <div className="mx-auto max-w-7xl px-4 py-8"><Skeleton className="h-[70vh]" /></div>;

  return (
    <div className="flex min-h-[calc(100dvh-65px)] flex-col lg:h-[calc(100dvh-65px)] lg:overflow-hidden">
      {/* toolbar */}
      <div className="shrink-0 border-b border-line bg-surface">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex min-w-0 items-center gap-3">
            <Link to={jobId ? `/jobs/${jobId}` : demoMode ? "/" : "/projects"} className="rounded-md p-1.5 text-muted hover:bg-sunken hover:text-ink" aria-label="Back"><ArrowLeft className="h-4 w-4" /></Link>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="truncate font-display text-lg">{plan.title}</h1>
                <Badge tone="accent">{cand!.label}</Badge>
                {isFreePlacement(plan.generator?.family) && <FreePlacementBadge />}
                {plan.house_type && plan.house_type !== "independent" && (
                  <Badge tone="neutral">{HOUSE_TYPES[plan.house_type as HouseType]?.label ?? plan.house_type}</Badge>
                )}
                {demoMode && <Badge tone="warn">Demo fixture</Badge>}
              </div>
              <p className="text-xs text-muted">
                {demoMode ? "Read-only fixture — run the backend to edit and export" : busy ? "Saving…" : `Version ${version} of ${maxVersion} · saved on the server`}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="secondary" size="sm" aria-label="Undo (previous version)" disabled={demoMode || busy || !version || version <= 1}
              onClick={() => setVersion((v) => (v ?? 1) - 1)} icon={<Undo2 className="h-4 w-4" />}><span className="hidden sm:inline">Undo</span></Button>
            <Button variant="secondary" size="sm" aria-label="Redo (next version)" disabled={demoMode || busy || !version || version >= maxVersion}
              onClick={() => setVersion((v) => (v ?? 1) + 1)} icon={<Redo2 className="h-4 w-4" />}><span className="hidden sm:inline">Redo</span></Button>
            <Link to={plan3dHref(planId, { version, level: floor.level, room: selected, job: jobId })} className={buttonCls("secondary", "sm")}
              title="Walk round and through this plan in 3D">
              <BoxIcon className="h-4 w-4" /> View in 3D
            </Link>
            <Button size="sm" icon={<Download className="h-4 w-4" />} disabled={demoMode} onClick={() => setExportOpen(true)}
              title={demoMode ? "Exports need the backend" : undefined}>Export</Button>
          </div>
        </div>
      </div>

      <div className="mx-auto grid w-full max-w-[1600px] flex-1 gap-4 p-4 lg:min-h-0 lg:grid-cols-[250px_minmax(0,1fr)_340px] lg:grid-rows-[minmax(0,1fr)]">
        {/* left panel */}
        <aside className="order-2 space-y-4 lg:order-1 lg:min-h-0 lg:overflow-y-auto lg:overscroll-contain lg:pr-1">
          {plan.floors.length > 1 && (
            <Panel title="Floor">
              <Segmented ariaLabel="Floor" value={String(floor.level)} onChange={(v) => { setLevel(Number(v)); setSelected(null); }}
                options={plan.floors.map((f) => ({ value: String(f.level), label: floorTab(f) }))} />
            </Panel>
          )}
          <Panel title="Layers">
            <ul className="space-y-1">
              {LAYERS.map((l) => {
                const off = hidden.includes(l.key);
                return (
                  <li key={l.key}>
                    <button className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-label hover:bg-sunken" aria-pressed={!off}
                      onClick={() => setHidden((h) => (off ? h.filter((x) => x !== l.key) : [...h, l.key]))}>
                      <span className={cx(off && "text-muted line-through")}>{l.label}</span>
                      {off ? <EyeOff className="h-3.5 w-3.5 text-muted" /> : <Eye className="h-3.5 w-3.5 text-accent" />}
                    </button>
                  </li>
                );
              })}
              {!demoMode && (
                <li>
                  <button className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-label hover:bg-sunken" aria-pressed={zones}
                    onClick={() => setZones((z) => !z)}>
                    <span className={cx(!zones && "text-muted")}>Vastu 3×3 grid</span>
                    {zones ? <Eye className="h-3.5 w-3.5 text-accent" /> : <EyeOff className="h-3.5 w-3.5 text-muted" />}
                  </button>
                </li>
              )}
            </ul>
          </Panel>
          <Panel title={`Rooms · ${floor.name}`}>
            <ul className="space-y-0.5">
              {floor.rooms.map((r) => (
                <li key={r.id}>
                  <button onClick={() => { setSelected(r.id); setTab("properties"); }}
                    className={cx("flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-label",
                      selected === r.id ? "bg-accent-soft text-accent-ink" : "hover:bg-sunken")}>
                    <span className="truncate">{r.name}</span>
                    <span className="shrink-0 text-xs text-muted">{formatArea(r.clear_area_m2, unit)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
          {job?.result?.candidates && job.result.candidates.length > 1 && (
            <Panel title="Other options">
              <ul className="space-y-1">
                {job.result.candidates.map((c) => (
                  <li key={c.plan_id}>
                    <Link to={`/plans/${c.plan_id}?job=${jobId}`} onClick={() => { setVersion(null); setSelected(null); }}
                      className={cx("flex items-center justify-between rounded-md px-2 py-1.5 text-label", c.plan_id === planId ? "bg-accent-soft text-accent-ink" : "hover:bg-sunken")}>
                      <span>{c.label}{isFreePlacement(c.family) && <span className="ml-1 text-2xs text-warn" title="Free placement (experimental)">free placement</span>}</span><span className="text-xs text-muted">{Math.round(c.score.total)}</span>
                    </Link>
                  </li>
                ))}
              </ul>
              <Link to={`/jobs/${jobId}/compare`} className="mt-2 block px-2 text-xs font-medium text-accent hover:underline">Compare all</Link>
            </Panel>
          )}
        </aside>

        {/* canvas: the 2D sheet */}
        <section className={cx("flex flex-col gap-2",
          maximized ? "fixed inset-0 z-40 bg-canvas p-3"
            : "order-1 h-[60vh] min-h-[380px] sm:h-[70vh] sm:min-h-[460px] lg:order-2 lg:h-full lg:min-h-0")}>
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-muted">{floor.name} · version {version}</span>
            <button type="button" onClick={() => setMaximized((m) => !m)} aria-label={maximized ? "Restore the view" : "Maximise the view"}
              title={maximized ? "Restore (Esc)" : "Maximise"} className="rounded-md border border-line p-1.5 hover:bg-sunken">
              {maximized ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
            </button>
          </div>
          <div className="min-h-0 flex-1">
            {svgError ? (
              <EmptyState title="Drawing unavailable">{svgError}</EmptyState>
            ) : svg ? (
              <PlanViewer svg={svg} selectedId={selected} onSelect={(id) => { setSelected(id); if (id) setTab("properties"); }}
                hiddenLayers={hidden} unitLabel={unit === "ft" ? "feet-inches" : "metres"} ariaLabel={`${floor.name} plan`}
                rooms={floor.rooms.map((r) => ({ id: r.id, name: r.name,
                  detail: `${formatLength(r.clear.w, unit)} × ${formatLength(r.clear.h, unit)} · ${formatArea(r.clear_area_m2, unit)}` }))} />
            ) : (
              <Skeleton className="h-full" />
            )}
          </div>
        </section>

        {/* right panel */}
        <aside className="order-3 min-w-0 lg:min-h-0">
          <div className="card flex h-full max-h-[80vh] min-h-0 flex-col lg:max-h-none">
            <div className="border-b border-line p-2">
              <Segmented ariaLabel="Panel" size="sm" value={tab} onChange={setTab}
                options={[
                  { value: "properties", label: "Properties" },
                  { value: "validation", label: <span className="flex items-center gap-1">Checks {cand!.validation.findings.some((f) => f.severity === "warning") && <span className="h-1.5 w-1.5 rounded-full bg-warn" />}</span> },
                  { value: "vastu", label: "Vastu" },
                  { value: "score", label: "Score" },
                ]} />
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4">
              {tab === "properties" && (room
                ? <RoomProperties key={room.id + version} room={room} unit={unit} floorRooms={floor.rooms} disabled={demoMode || busy} step={step}
                    onRename={(name) => runEdit({ type: "rename_room", level: floor.level, room_id: room.id, name }, (c) => {
                      c.plan.floors.find((f) => f.level === floor.level)!.rooms.find((r) => r.id === room.id)!.name = name;
                      return c;
                    })}
                    onMove={(side, delta) => runEdit({ type: "move_wall", level: floor.level, room_id: room.id, side, delta_mm: delta })}
                    onSwap={(other) => runEdit({ type: "swap_rooms", level: floor.level, room_a: room.id, room_b: other })} />
                : <FloorSummary candidate={cand!} level={floor.level} />)}
              {tab === "validation" && <ValidationPanel findings={cand!.validation.findings} valid={cand!.validation.valid} onFocus={focus} assumptions={plan.assumptions} />}
              {tab === "vastu" && <VastuPanel report={cand!.vastu} onFocus={focus} />}
              {tab === "score" && <ScorePanel score={cand!.score} metrics={cand!.metrics} ranking={cand!.ranking} trace={cand!.trace} />}
            </div>
          </div>
        </aside>
      </div>
      {!demoMode && version != null && (
        <ExportDialog open={exportOpen} onClose={() => setExportOpen(false)} planId={planId} version={version} floors={plan.floors} />
      )}
    </div>
  );
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="card p-3">
      <h2 className="mb-2 px-2 section-label">{title}</h2>
      {children}
    </div>
  );
}

function RoomProperties({ room, unit, floorRooms, disabled, step, onRename, onMove, onSwap }: {
  room: RoomGeometry; unit: "ft" | "m"; floorRooms: RoomGeometry[]; disabled: boolean; step: number;
  onRename: (name: string) => void; onMove: (side: Direction, delta: number) => void; onSwap: (other: string) => void;
}) {
  const [name, setName] = useState(room.name);
  const [swapWith, setSwapWith] = useState("");
  const pct = Math.min(160, (room.clear_area_m2 / room.spec.target_area_m2) * 100);
  const sides: { side: Direction; label: string; grow: number }[] = useMemo(() => [
    { side: "north", label: "North wall", grow: step }, { side: "south", label: "South wall", grow: -step },
    { side: "east", label: "East wall", grow: step }, { side: "west", label: "West wall", grow: -step },
  ], [step]);
  return (
    <div className="space-y-5">
      <div>
        <p className="section-label">{ROOM_LABELS[room.type] ?? room.type}</p>
        <form className="mt-1 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim() && name !== room.name) onRename(name.trim()); }}>
          <Input value={name} maxLength={40} onChange={(e) => setName(e.target.value)} disabled={disabled} aria-label="Room name" />
          <Button type="submit" size="md" variant="secondary" disabled={disabled || !name.trim() || name === room.name}>Rename</Button>
        </form>
      </div>
      <dl className="grid grid-cols-2 gap-3 text-label">
        <Stat k="Clear size" v={`${formatLength(room.clear.w, unit)} × ${formatLength(room.clear.h, unit)}`} />
        <Stat k="Clear area" v={formatArea(room.clear_area_m2, unit)} />
        <Stat k="Zone" v={ZONE_NAMES[room.zone] ?? room.zone} />
        <Stat k="Outside walls" v={room.is_open ? "Open space" : room.exterior_sides.length ? room.exterior_sides.join(", ") : "None"} />
        <Stat k="Min. size" v={`${formatLength(room.spec.min_short_mm, unit)} · ${formatArea(room.spec.min_area_m2, unit)}`} />
        <Stat k="Source" v={room.provenance === "inferred" ? "Added by the planner" : "Your requirement"} />
      </dl>
      <div>
        <div className="flex justify-between text-xs text-muted"><span>Area vs target ({formatArea(room.spec.target_area_m2, unit)})</span><span>{Math.round((room.clear_area_m2 / room.spec.target_area_m2) * 100)}%</span></div>
        <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-sunken"><div className={cx("h-full rounded-full", pct > 135 || pct < 85 ? "bg-warn" : "bg-accent")} style={{ width: `${pct / 1.6}%` }} /></div>
      </div>
      <div>
        <h3 className="text-label font-medium">Adjust walls</h3>
        <p className="text-xs text-muted">Moves a shared interior wall by {unit === "ft" ? '3"' : "10 cm"}. The server re-checks everything and rejects unsafe edits.</p>
        <ul className="mt-2 space-y-1.5">
          {sides.map((s) => (
            <li key={s.side} className="flex items-center justify-between text-label">
              <span>{s.label}</span>
              <span className="flex gap-1">
                <Button size="sm" variant="secondary" disabled={disabled} aria-label={`Shrink from ${s.side}`} onClick={() => onMove(s.side, -s.grow)} icon={<Minus className="h-3.5 w-3.5" />} />
                <Button size="sm" variant="secondary" disabled={disabled} aria-label={`Grow to the ${s.side}`} onClick={() => onMove(s.side, s.grow)} icon={<Plus className="h-3.5 w-3.5" />} />
              </span>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h3 className="text-label font-medium">Swap position</h3>
        <div className="mt-2 flex gap-2">
          <Select value={swapWith} onChange={(e) => setSwapWith(e.target.value)} disabled={disabled} aria-label="Swap with">
            <option value="">Choose a room…</option>
            {floorRooms.filter((r) => r.id !== room.id).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </Select>
          <Button variant="secondary" disabled={disabled || !swapWith} onClick={() => onSwap(swapWith)}>Swap</Button>
        </div>
      </div>
    </div>
  );
}

function floorTab(f: { level: number; repeats?: number }): string {
  if (f.level < 0) return "Basement";
  if (f.level === 0) return "Ground";
  const n = f.repeats ?? 1;
  return n > 1 ? `Typical (${f.level}–${f.level + n - 1})` : `Floor ${f.level}`;
}

/** An apartment building's area statement: flats, their carpet areas, and what the core and corridor take. */
function AreaStatement({ a, unit }: { a: ApartmentSummary; unit: Unit }) {
  return (
    <div className="rounded-xl border border-line p-3">
      <p className="section-label">Area statement · concept</p>
      <dl className="mt-2 grid grid-cols-2 gap-3">
        <Stat k="Flats" v={`${a.flats_per_floor} per floor × ${a.typical_floors} = ${a.total_flats}`} />
        <Stat k="Lifts · staircases" v={`${a.lifts} · ${a.stairs}`} />
        <Stat k="Floor plate" v={formatArea(a.plate_m2, unit)} />
        <Stat k="Flats use" v={`${Math.round(a.efficiency * 100)}% of each floor`} />
      </dl>
      <table className="mt-3 w-full text-xs">
        <thead><tr className="text-left text-muted"><th className="font-medium">Flat</th><th className="font-medium">Side</th><th className="text-right font-medium">Carpet</th></tr></thead>
        <tbody>
          {a.flats.map((f) => (
            <tr key={f.unit} className="border-t border-line">
              <td className="py-1">{f.unit} · {f.bedrooms} bed</td>
              <td>{f.row === "front" ? "road side" : f.row === "side" ? "beside the core" : "rear"}</td>
              <td className="text-right tabular-nums">{formatArea(f.carpet_m2, unit)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-muted">Corridor and core: {formatArea(a.common_m2, unit)} per floor. All flats: {formatArea(a.total_carpet_m2, unit)}.</p>
    </div>
  );
}

function Stat({ k, v }: { k: string; v: string }) {
  return <div><dt className="text-xs text-muted">{k}</dt><dd className="mt-0.5 font-medium capitalize-first">{v}</dd></div>;
}

function FloorSummary({ candidate, level }: { candidate: Candidate; level: number }) {
  const plan = candidate.plan;
  const unit = plan.display_unit;
  const f = plan.floors.find((x) => x.level === level)!;
  const total = f.rooms.filter((r) => !r.is_open).reduce((s, r) => s + r.clear_area_m2, 0);
  // footprint in frontage × depth terms (world x/y swap for east/west roads)
  const fp = plan.plot.footprint;
  const [fw, fd] = plan.plot.road_side === "east" || plan.plot.road_side === "west" ? [fp.h, fp.w] : [fp.w, fp.h];
  return (
    <div className="space-y-4 text-label">
      <Alert tone="info" title="Select a room">Click a room on the drawing or in the list to see its dimensions and edit it.</Alert>
      <dl className="grid grid-cols-2 gap-3">
        <Stat k="Plot" v={`${formatLength(plan.plot.frontage_mm, unit)} × ${formatLength(plan.plot.depth_mm, unit)}`} />
        <Stat k="Road side" v={plan.plot.road_side} />
        <Stat k="Footprint" v={`${formatLength(fw, unit)} × ${formatLength(fd, unit)}`} />
        <Stat k="Carpet area (floor)" v={formatArea(total, unit)} />
        <Stat k="Walls" v={`${plan.wall_spec.exterior_mm} / ${plan.wall_spec.interior_mm} mm`} />
        <Stat k="Rooms" v={String(f.rooms.length)} />
      </dl>
      {plan.apartment && <AreaStatement a={plan.apartment} unit={unit} />}
      {plan.plot.footprint_provisional && <Alert tone="warn" title="Provisional footprint">Setbacks were not confirmed against local rules.</Alert>}
      <p className="flex gap-2 text-xs text-muted"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />{plan.dimension_convention}</p>
    </div>
  );
}
