// Interior and Exterior: every finish slot of that side of the house (wall paint, feature wall, ceiling, the floors of
// each kind of room, bathroom tiles, kitchen counter, doors, frames, facade, roof ...), what it is now at the chosen
// scope and where that comes from, and a picker. Choosing a swatch previews it; Apply keeps it.

import { ChevronDown, ChevronRight, RotateCcw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { cx } from "../../../components/ui";
import { SLOT_BY_ID, SLOTS, type SlotId, tokenLabel } from "../design/catalog";
import { setSlot } from "../design/document";
import { originalFinishes, slotValueAt } from "../design/resolve";
import { scopeFor, scopeWords } from "./ScopePicker";
import { FinishPicker, Swatch } from "./Swatches";
import type { Workspace } from "./types";

/** Interior slots that make sense in a room of a type (the rest are hidden in a room's scope). */
const ROOM_SLOTS: Record<string, SlotId[]> = {
  bathroom: ["interiorWall", "bathroomWall", "bathroomFloor", "ceiling", "internalDoor", "doorFrame", "handle", "fixtureMetal"],
  kitchen: ["interiorWall", "featureWall", "kitchenFloor", "kitchenCounter", "cabinetry", "ceiling", "internalDoor", "doorFrame", "handle", "fixtureMetal"],
  bedroom: ["interiorWall", "featureWall", "bedroomFloor", "ceiling", "bedFabric", "curtain", "rug", "cabinetry", "internalDoor", "doorFrame", "handle"],
  living: ["interiorWall", "featureWall", "livingFloor", "ceiling", "sofaFabric", "curtain", "rug", "cabinetry", "internalDoor", "doorFrame", "handle"],
  pooja: ["interiorWall", "poojaFloor", "ceiling", "cabinetry", "internalDoor", "doorFrame"],
  staircase: ["interiorWall", "stairFinish", "railing", "ceiling"],
};

export function FinishesTab({ ws, area, scopeKey }: { ws: Workspace; area: "interior" | "exterior"; scopeKey: string }) {
  const ctx = { model: ws.model, storey: ws.storey, room: area === "interior" && ws.room ? { id: ws.room.id, name: ws.room.name } : null };
  const scope = scopeFor(ctx, scopeKey, area === "interior");
  const [open, setOpen] = useState<SlotId | null>(null);
  const [pending, setPending] = useState<{ slot: SlotId; token: string } | null>(null);
  useEffect(() => () => ws.design.preview(null), []); // eslint-disable-line react-hooks/exhaustive-deps

  const roomType = scope.kind === "room" ? ws.room?.type : null;
  const allowed = roomType ? ROOM_SLOTS[roomType === "dining" || roomType === "family_lounge" ? "living" : roomType === "study" ? "bedroom" : roomType] : null;
  const slots = SLOTS.filter((s) => s.area === area && (!allowed || allowed.includes(s.id)));
  // what each surface is made of before any finish, for the "Original finish" swatches
  const originals = useMemo(() => originalFinishes(ws.plan, ws.base), [ws.plan, ws.base]);

  const pick = (slot: SlotId, token: string) => {
    setPending({ slot, token });
    ws.design.preview(setSlot(ws.design.doc, scope, slot, token));
  };
  const cancel = () => { setPending(null); ws.design.preview(null); };
  // a preview was for the scope it was made on
  const scopeId = JSON.stringify(scope);
  useEffect(() => { if (pending) cancel(); setOpen(null); }, [scopeId]); // eslint-disable-line react-hooks/exhaustive-deps
  const apply = () => {
    if (!pending) return;
    const label = `${SLOT_BY_ID.get(pending.slot)!.label}: ${tokenLabel(pending.token)} on ${scopeWords(scope, ctx)}`;
    ws.design.change((d) => setSlot(d, scope, pending.slot, pending.token), label);
    setPending(null);
  };

  return (
    <div className="space-y-3">
      {area === "interior" && !ws.room && <p className="text-2xs text-muted">Select a room (click its floor, or pick it in Selected) to change that room only.</p>}
      <ul className="divide-y divide-line rounded-lg border border-line" aria-label={`${area === "interior" ? "Interior" : "Exterior"} finishes`}>
        {slots.map((s) => {
          const cur = slotValueAt(ws.design.doc, scope, s.id);
          const shownToken = pending?.slot === s.id ? pending.token : cur.token;
          const own = cur.source === "Set here";
          return (
            <li key={s.id}>
              <button type="button" onClick={() => { cancel(); setOpen(open === s.id ? null : s.id); }} aria-expanded={open === s.id}
                className="flex w-full items-center gap-2 px-2 py-1.5 text-left hover:bg-sunken">
                {open === s.id ? <ChevronDown className="h-3.5 w-3.5 text-muted" /> : <ChevronRight className="h-3.5 w-3.5 text-muted" />}
                <Swatch id={shownToken} size="sm" original={originals.get(s.id)} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-medium">{s.label}</span>
                  <span className="block truncate text-2xs text-muted">{cur.token ? tokenLabel(shownToken) : "Original finish"} · {cur.source}</span>
                </span>
              </button>
              {open === s.id && (
                <div className={cx("space-y-2 bg-sunken/40 px-2 pb-2 pt-1")}>
                  <FinishPicker categories={s.categories} value={shownToken} label={s.label} onPick={(t) => pick(s.id, t)} />
                  <div className="flex flex-wrap items-center gap-1.5">
                    {pending?.slot === s.id && (
                      <>
                        <button type="button" onClick={apply} className="rounded-md bg-accent px-2 py-1 text-2xs font-medium text-white">Apply to {scopeWords(scope, ctx)}</button>
                        <button type="button" onClick={cancel} className="rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken">Cancel</button>
                      </>
                    )}
                    {own && !pending && (
                      <button type="button" onClick={() => ws.design.change((d) => setSlot(d, scope, s.id, null), `Reset ${s.label} on ${scopeWords(scope, ctx)}`)}
                        className="flex items-center gap-1 rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken">
                        <RotateCcw className="h-3 w-3" /> Reset to {scope.kind === "building" ? "the theme" : "the scope above"}
                      </button>
                    )}
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
