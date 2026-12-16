// Interior and Exterior: every finish slot of that side of the house, in groups (walls, ceilings, floors, kitchen,
// bathrooms, the pooja room, doors, furniture and fabrics; the facade, the base, the roof, the site, doors and
// windows, railings), each with what it is now at the scope chosen above the tabs and where that comes from. A slot
// opens a grid of finishes; choosing one previews it on the house, Apply keeps it, Cancel goes back. With a room as
// the scope only the finishes that suit that kind of room are offered. Groups can be searched; several can be open.

import {
  Armchair, Bath, BrickWall, Building2, CookingPot, DoorOpen, Fence, Flame, Footprints, House, LayoutGrid, PanelTop, RotateCcw, Search, Trees,
} from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { cx } from "../../../components/ui";
import { Disclosure, PanelEmpty, SearchInput } from "../../../components/ui/studio";
import { SLOT_BY_ID, SLOTS, type SlotId, tokenLabel } from "../design/catalog";
import { setSlot } from "../design/document";
import { originalFinishes, slotValueAt } from "../design/resolve";
import { scopeFor, scopeWords } from "./ScopePicker";
import { FinishPicker, Swatch } from "./Swatches";
import type { Workspace } from "./types";

const I = "h-4 w-4";

export interface SlotGroup { id: string; label: string; icon: ReactNode; slots: SlotId[] }

/** The Interior tab's groups. Lighting and decor have no finish slots in the design (their pieces are chosen on the
 * Selected tab), so they have no group here rather than controls that would change nothing. */
export const INTERIOR_GROUPS: SlotGroup[] = [
  { id: "walls", label: "Walls", icon: <BrickWall className={I} aria-hidden />, slots: ["interiorWall", "featureWall"] },
  { id: "ceilings", label: "Ceilings", icon: <PanelTop className={I} aria-hidden />, slots: ["ceiling"] },
  { id: "floors", label: "Living and bedroom floors", icon: <LayoutGrid className={I} aria-hidden />, slots: ["livingFloor", "bedroomFloor"] },
  { id: "kitchen", label: "Kitchen", icon: <CookingPot className={I} aria-hidden />, slots: ["kitchenFloor", "kitchenCounter"] },
  { id: "bathroom", label: "Bathrooms", icon: <Bath className={I} aria-hidden />, slots: ["bathroomFloor", "bathroomWall", "fixtureMetal"] },
  { id: "pooja", label: "Pooja room", icon: <Flame className={I} aria-hidden />, slots: ["poojaFloor"] },
  { id: "stairs", label: "Stairs", icon: <Footprints className={I} aria-hidden />, slots: ["stairFinish"] },
  { id: "doors", label: "Doors and hardware", icon: <DoorOpen className={I} aria-hidden />, slots: ["internalDoor", "doorFrame", "handle"] },
  { id: "furniture", label: "Furniture and fabrics", icon: <Armchair className={I} aria-hidden />, slots: ["cabinetry", "sofaFabric", "bedFabric", "curtain", "rug"] },
];

export const EXTERIOR_GROUPS: SlotGroup[] = [
  { id: "facade", label: "Facade", icon: <Building2 className={I} aria-hidden />, slots: ["exteriorWall", "exteriorAccent", "exteriorTrim", "cladding"] },
  { id: "base", label: "Plinth and steps", icon: <Footprints className={I} aria-hidden />, slots: ["plinth"] },
  { id: "roof", label: "Roof and terrace", icon: <House className={I} aria-hidden />, slots: ["roof", "terraceFloor"] },
  { id: "site", label: "Parking, paths and compound", icon: <Trees className={I} aria-hidden />, slots: ["parkingFloor", "paving", "compoundWall"] },
  { id: "openings", label: "Doors and windows", icon: <DoorOpen className={I} aria-hidden />, slots: ["mainDoor", "windowFrame", "glass"] },
  { id: "railings", label: "Railings", icon: <Fence className={I} aria-hidden />, slots: ["railing"] },
];

/** Interior slots that make sense in a room of a type (the rest are hidden in a room's scope). */
export const ROOM_SLOTS: Record<string, SlotId[]> = {
  bathroom: ["interiorWall", "bathroomWall", "bathroomFloor", "ceiling", "internalDoor", "doorFrame", "handle", "fixtureMetal"],
  kitchen: ["interiorWall", "featureWall", "kitchenFloor", "kitchenCounter", "cabinetry", "ceiling", "internalDoor", "doorFrame", "handle", "fixtureMetal"],
  bedroom: ["interiorWall", "featureWall", "bedroomFloor", "ceiling", "bedFabric", "curtain", "rug", "cabinetry", "internalDoor", "doorFrame", "handle"],
  living: ["interiorWall", "featureWall", "livingFloor", "ceiling", "sofaFabric", "curtain", "rug", "cabinetry", "internalDoor", "doorFrame", "handle"],
  pooja: ["interiorWall", "poojaFloor", "ceiling", "cabinetry", "internalDoor", "doorFrame"],
  staircase: ["interiorWall", "stairFinish", "railing", "ceiling"],
};

/** The slots a room of this type offers (null: every slot, for room types without their own list). */
export function slotsForRoom(type: string | null | undefined): SlotId[] | null {
  if (!type) return null;
  const kind = type === "dining" || type === "family_lounge" ? "living" : type === "study" ? "bedroom" : type;
  return ROOM_SLOTS[kind] ?? null;
}

export function FinishesTab({ ws, area, scopeKey }: { ws: Workspace; area: "interior" | "exterior"; scopeKey: string }) {
  const ctx = { model: ws.model, storey: ws.storey, room: area === "interior" && ws.room ? { id: ws.room.id, name: ws.room.name } : null };
  const scope = scopeFor(ctx, scopeKey, area === "interior");
  const [editing, setEditing] = useState<SlotId | null>(null);
  const [pending, setPending] = useState<{ slot: SlotId; token: string } | null>(null);
  const [query, setQuery] = useState("");
  const groupsAll = area === "interior" ? INTERIOR_GROUPS : EXTERIOR_GROUPS;
  const [open, setOpen] = useState<Set<string>>(() => new Set([groupsAll[0].id]));
  // leaving the tab drops a preview that was not applied, and says so rather than losing it silently
  const unapplied = useRef<{ slot: SlotId; token: string } | null>(null);
  unapplied.current = pending;
  const dropped = (p: { slot: SlotId; token: string }) =>
    ws.notify(`Not applied: ${tokenLabel(p.token)} for ${SLOT_BY_ID.get(p.slot)!.label.toLowerCase()} was only a preview. Pick it again and press Apply to keep it.`, "bad");
  useEffect(() => () => {
    ws.design.preview(null);
    if (unapplied.current) dropped(unapplied.current);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const roomType = scope.kind === "room" ? ws.room?.type : null;
  const allowed = slotsForRoom(roomType);
  // what each surface is made of before any finish, for the "Original finish" swatches
  const originals = useMemo(() => originalFinishes(ws.plan, ws.base), [ws.plan, ws.base]);
  const where = scopeWords(scope, ctx);

  const pick = (slot: SlotId, token: string) => {
    setPending({ slot, token });
    ws.design.preview(setSlot(ws.design.doc, scope, slot, token));
  };
  const cancel = () => { unapplied.current = null; setPending(null); ws.design.preview(null); };
  // a preview was for the scope it was made on
  const scopeId = JSON.stringify(scope);
  useEffect(() => { if (pending) { dropped(pending); cancel(); } setEditing(null); }, [scopeId]); // eslint-disable-line react-hooks/exhaustive-deps
  const apply = () => {
    if (!pending) return;
    const label = `${SLOT_BY_ID.get(pending.slot)!.label}: ${tokenLabel(pending.token)} on ${where}`;
    ws.design.change((d) => setSlot(d, scope, pending.slot, pending.token), label);
    ws.notify(`${SLOT_BY_ID.get(pending.slot)!.label} on ${where}: ${tokenLabel(pending.token)}.`, "ok");
    unapplied.current = null;
    setPending(null);
  };
  // the page asks before anything drops the preview
  useEffect(() => {
    ws.holdPreview(pending ? {
      what: `${tokenLabel(pending.token)} for ${SLOT_BY_ID.get(pending.slot)!.label.toLowerCase()} on ${where}`,
      applyLabel: "Apply", apply, discard: cancel,
    } : null);
  });
  useEffect(() => () => ws.holdPreview(null), []); // eslint-disable-line react-hooks/exhaustive-deps

  const q = query.trim().toLowerCase();
  const groups = groupsAll
    .map((g) => {
      const slots = g.slots.filter((id) => SLOTS.some((s) => s.id === id && s.area === area) && (!allowed || allowed.includes(id)));
      const hit = !q || g.label.toLowerCase().includes(q);
      return { ...g, slots: hit ? slots : slots.filter((id) => {
        const s = SLOT_BY_ID.get(id)!;
        const cur = slotValueAt(ws.design.doc, scope, id).token;
        return s.label.toLowerCase().includes(q) || (!!cur && tokenLabel(cur).toLowerCase().includes(q));
      }) };
    })
    .filter((g) => g.slots.length > 0);
  const toggle = (id: string) => setOpen((o) => { const n = new Set(o); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  return (
    <div className="space-y-3">
      {area === "interior" && scope.kind === "room" && allowed && (
        <p className="text-2xs text-muted">The finishes that suit {ctx.room?.name ?? "this room"}.</p>
      )}
      {area === "interior" && !ws.room && (
        <p className="text-2xs text-muted">To change one room only, select it (click its floor in the view, or pick it on Selected).</p>
      )}
      <SearchInput value={query} onChange={setQuery} placeholder={area === "interior" ? "Search walls, floors, kitchen…" : "Search facade, roof, paving…"}
        label={`Search ${area} finishes`} />
      {groups.length === 0 ? (
        <PanelEmpty icon={<Search className="h-5 w-5" />} title="Nothing matches"
          action={<button type="button" onClick={() => setQuery("")} className="text-xs font-medium text-accent-ink hover:underline">Clear the search</button>}>
          Try another word.
        </PanelEmpty>
      ) : (
        <div className="space-y-2" aria-label={`${area === "interior" ? "Interior" : "Exterior"} finishes`} role="list">
          {groups.map((g) => {
            const values = g.slots.map((id) => ({ id, ...slotValueAt(ws.design.doc, scope, id) }));
            const changed = values.filter((v) => v.source === "Set here").length;
            const isOpen = !!q || open.has(g.id);
            return (
              <div key={g.id} role="listitem" className="overflow-hidden rounded-xl border border-line bg-surface">
                <Disclosure open={isOpen} onToggle={() => toggle(g.id)} id={`${area}-${g.id}`}
                  headerClassName="px-2.5 py-2 hover:bg-sunken/60"
                  header={(
                    <span className="flex min-w-0 flex-1 items-center gap-2">
                      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-sunken text-ink">{g.icon}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-xs font-semibold">{g.label}</span>
                        <span className="block truncate text-[10px] text-muted">{g.slots.length} finish{g.slots.length > 1 ? "es" : ""}{changed > 0 ? ` · ${changed} set here` : ""}</span>
                      </span>
                      <span className="flex shrink-0 -space-x-1">
                        {values.slice(0, 4).map((v) => <Swatch key={v.id} id={v.token} size="sm" original={originals.get(v.id)} className="!h-5 !w-5 rounded-full ring-2 ring-surface" />)}
                      </span>
                    </span>
                  )}>
                  <ul className="divide-y divide-line border-t border-line">
                    {values.map((v) => {
                      const s = SLOT_BY_ID.get(v.id)!;
                      const isPending = pending?.slot === v.id;
                      const shownToken = isPending ? pending.token : v.token;
                      const own = v.source === "Set here";
                      const edit = editing === v.id;
                      return (
                        <li key={v.id} className={cx(edit && "bg-sunken/40")}>
                          <button type="button" onClick={() => ws.guard(() => setEditing(edit ? null : v.id))} aria-expanded={edit}
                            className="flex w-full items-center gap-2.5 px-2.5 py-2 text-left hover:bg-sunken/60">
                            <Swatch id={shownToken} original={originals.get(v.id)} className="!h-10 !w-10 rounded-lg shadow-inner" />
                            <span className="min-w-0 flex-1">
                              <span className="block truncate text-xs font-medium">{s.label}</span>
                              <span className="block truncate text-2xs text-muted">{shownToken ? tokenLabel(shownToken) : "Original finish"}</span>
                            </span>
                            {/* where the value comes from; an untouched surface already says "Original finish" */}
                            {(shownToken || isPending) && (
                              <span className={cx("shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-medium",
                                isPending ? "bg-warn/15 text-warn" : own ? "bg-accent-soft text-accent-ink" : "bg-sunken text-muted")}>
                                {isPending ? "Preview" : own ? "Set here" : v.source}
                              </span>
                            )}
                          </button>
                          {edit && (
                            <div className="space-y-2 px-2.5 pb-3 pt-1">
                              <FinishPicker categories={s.categories} value={shownToken} label={s.label} onPick={(t) => pick(v.id, t)} />
                              {own && !pending && (
                                <button type="button" onClick={() => ws.design.change((d) => setSlot(d, scope, v.id, null), `Reset ${s.label} on ${where}`)}
                                  className="flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-2xs font-medium hover:bg-sunken">
                                  <RotateCcw className="h-3 w-3" /> Reset to {scope.kind === "building" ? "the theme" : "the scope above"}
                                </button>
                              )}
                            </div>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </Disclosure>
              </div>
            );
          })}
        </div>
      )}
      {pending && (
        <div className="sticky bottom-0 z-10 -mx-3 -mb-3 flex items-center justify-between gap-2 border-t border-accent/40 bg-surface/95 px-3 py-2 text-xs shadow-[0_-6px_16px_-8px_rgba(0,0,0,0.2)] backdrop-blur" role="status">
          <span className="flex min-w-0 items-center gap-2">
            <Swatch id={pending.token} size="sm" />
            <span className="min-w-0 truncate">Previewing <b>{tokenLabel(pending.token)}</b> for {SLOT_BY_ID.get(pending.slot)!.label.toLowerCase()} on {where}</span>
          </span>
          <span className="flex shrink-0 gap-1.5">
            <button type="button" onClick={cancel} className="h-8 rounded-lg border border-line px-3 font-medium hover:bg-sunken">Cancel</button>
            <button type="button" onClick={apply} className="h-8 rounded-lg bg-accent px-3 font-semibold text-white hover:bg-accent-ink">Apply</button>
          </span>
        </div>
      )}
    </div>
  );
}
