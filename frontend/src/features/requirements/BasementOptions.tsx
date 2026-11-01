import { Field, Segmented } from "../../components/ui";
import type { RequirementsInput } from "../../lib/types";
import type { Patch } from "./Steps";

const HINTS = {
  ground: {
    parking: "The ground floor is the parking (with the entrance lobby and stairs); your floors start on the first floor, as in a stilt house.",
    storage: "The ground floor holds open storage and stores (with the entrance lobby and stairs); your floors start on the first floor.",
  },
  below: {
    parking: "Cars park below ground: a ramp when the plot is long enough, otherwise a car lift from a ground-floor bay.",
    storage: "Stores below ground, reached by the same staircase (and lift). No windows.",
  },
} as const;

/** Where the basement is and what it is for: asked once the basement is switched on. */
export function BasementOptions({ req, patch }: { req: RequirementsInput; patch: Patch }) {
  if (!req.building.basement) return null;
  const level = req.building.basement_level ?? "below";
  const use = req.building.basement_use ?? "storage";
  return (
    <div className="mt-3 grid gap-3 sm:grid-cols-2">
      <Field label="Where is the basement?">
        <Segmented ariaLabel="Basement level" value={level}
          onChange={(v) => patch((d) => { d.building.basement_level = v; }, ["building.basement_level"])}
          options={[{ value: "below", label: "Below ground" }, { value: "ground", label: "At ground level" }]} />
      </Field>
      <Field label="Used for">
        <Segmented ariaLabel="Basement use" value={use}
          onChange={(v) => patch((d) => { d.building.basement_use = v; }, ["building.basement_use"])}
          options={[{ value: "parking", label: "Parking" }, { value: "storage", label: "Storage" }]} />
      </Field>
      <p className="field-hint sm:col-span-2">{HINTS[level][use]}</p>
    </div>
  );
}
