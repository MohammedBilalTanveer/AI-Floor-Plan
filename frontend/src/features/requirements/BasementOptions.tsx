import { Field, Segmented } from "../../components/ui";
import { PRESETS } from "../../lib/requirements";
import type { RequirementsInput } from "../../lib/types";
import type { Patch } from "./Steps";

/** What the basement is for: cars only, cars with a store beside them, or stores (no cars). */
export type BasementChoice = "parking" | "parking_store" | "storage";

const HINTS: Record<"ground" | "below", Record<BasementChoice, string>> = {
  ground: {
    parking: "The ground floor is only for parking (with the entrance lobby and stairs); your floors start on the first floor, as in a stilt house.",
    parking_store: "The ground floor is for parking with a store beside the cars (and the entrance lobby and stairs); your floors start on the first floor.",
    storage: "The ground floor holds open storage and stores (with the entrance lobby and stairs); your floors start on the first floor.",
  },
  below: {
    parking: "The basement is only for parking: cars go down by a car lift from a ground-floor bay (a ramp is not planned: it would need more length than most plots have).",
    parking_store: "Parking below ground with a store beside the cars; cars go down by a car lift from a ground-floor bay.",
    storage: "Stores below ground, reached by the same staircase (and lift). No windows.",
  },
};

export function basementChoice(req: RequirementsInput): BasementChoice {
  if ((req.building.basement_use ?? "storage") !== "parking") return "storage";
  const below = req.floors.find((f) => f.level < 0);
  return below && below.rooms.length > 0 ? "parking_store" : "parking";
}

/** Where the basement is and what it is for: asked once the basement is switched on. Parking only empties the
 * basement's rooms (the parking is planned on its own); parking + store keeps a store beside the cars. */
export function BasementOptions({ req, patch }: { req: RequirementsInput; patch: Patch }) {
  if (!req.building.basement) return null;
  const level = req.building.basement_level ?? "below";
  const choice = basementChoice(req);
  const choose = (v: BasementChoice) => patch((d) => {
    d.building.basement_use = v === "storage" ? "storage" : "parking";
    let below = d.floors.find((f) => f.level < 0);
    if (!below) {
      below = { level: -1, rooms: [] };
      d.floors = [below, ...d.floors];
    }
    if (v === "parking") below.rooms = [];
    else if (!below.rooms.some((r) => r.type === "store")) {
      below.rooms = [...PRESETS.base_store.rooms.map((r) => ({ ...r })), ...below.rooms];
    }
  }, ["building.basement_use", "floors.-1.rooms"]);
  return (
    <div className="mt-3 grid gap-3 sm:grid-cols-2">
      <Field label="Where is the basement?">
        <Segmented ariaLabel="Basement level" value={level}
          onChange={(v) => patch((d) => { d.building.basement_level = v; }, ["building.basement_level"])}
          options={[{ value: "below", label: "Below ground" }, { value: "ground", label: "At ground level" }]} />
      </Field>
      <Field label="Used for">
        <Segmented ariaLabel="Basement use" value={choice} onChange={choose}
          options={[{ value: "parking", label: "Parking only" }, { value: "parking_store", label: "Parking + store" },
            { value: "storage", label: "Storage" }]} />
      </Field>
      <p className="field-hint sm:col-span-2">{HINTS[level][choice]}</p>
    </div>
  );
}
