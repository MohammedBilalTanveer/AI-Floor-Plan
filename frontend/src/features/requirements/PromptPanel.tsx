import { Sparkles, Undo2, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError } from "../../lib/api";
import { HOUSE_TYPES } from "../../lib/houseTypes";
import { floorName, restoreField, roomsText } from "../../lib/requirements";
import type { FieldConflict, HouseType, ParseResponse, RequirementsInput } from "../../lib/types";
import { Alert, Badge, Button } from "../../components/ui";
import { InfoButton } from "../../components/help/Help";

export const EXAMPLE =
  "I have a 30 ft × 40 ft rectangular plot. The road is on the east side and the plot is east-facing. I want a two-floor house. " +
  "The ground floor should have a 2BHK, living room, kitchen, two bathrooms, staircase, and parking if feasible. " +
  "The first floor should have a family lounge and two bedrooms with attached bathrooms. Consider Vastu.";

const LABELS: Record<string, string> = {
  "plot.width": "Frontage", "plot.length": "Depth", "plot.unit": "Unit", "plot.facing": "Facing",
  "plot.road_sides": "Road sides", "plot.stated_area": "Plot area", "plot.setbacks": "Setbacks",
  "building.floors": "Floors", "building.parking": "Car parking", "building.parking_required": "Parking",
  "preferences.vastu_enabled": "Vastu", "preferences.vastu_strength": "Vastu strength",
  "preferences.ventilation_priority": "Daylight & ventilation",
  "building.house_type": "Type of house", "building.units_per_floor": "Flats per floor", "building.lift": "Lift",
  "building.basement": "Basement", "building.stair_type": "Staircase", "plot.shape": "Plot shape",
  "building.side_entrance": "Side door",
};

export function fieldLabel(field: string): string {
  const m = /^floors\.(-?\d+)\.rooms$/.exec(field);
  return m ? floorName(Number(m[1])) : LABELS[field] ?? field;
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function showValue(field: string, v: unknown, unit?: string | null): string {
  if (v == null) return "not set";
  if (field.startsWith("floors.")) return Array.isArray(v) && v.length ? roomsText(v) : "no rooms";
  if (field === "building.parking_required") return v ? "must fit" : "only if it fits";
  if (field === "building.house_type") return HOUSE_TYPES[v as HouseType]?.label ?? String(v);
  if (field === "building.stair_type") return v === "external" ? "Outside" : "Inside";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (field === "plot.width" || field === "plot.length") return `${v} ${unit ?? ""}`.trim();
  if (field === "plot.unit") return v === "ft" ? "Feet" : "Metres";
  if (field === "building.floors") return v === 1 ? "Ground only" : `G + ${Number(v) - 1}`;
  if (Array.isArray(v)) return v.map((x) => cap(String(x))).join(", ");
  if (typeof v === "object") return Object.entries(v as object).map(([k, x]) => `${k} ${x}`).join(" · ");
  return typeof v === "string" ? cap(v) : String(v);
}

function get(obj: any, path: string): unknown {
  const m = /^floors\.(-?\d+)\.rooms$/.exec(path);
  if (m) return obj.floors?.find((f: any) => f.level === Number(m[1]))?.rooms;
  return path.split(".").reduce((o, k) => (o == null ? o : o[k]), obj);
}

/** What the description filled, in plain words: "Plot 30 × 40 ft", "Facing East", "Ground floor: …". */
function filledItems(r: ParseResponse): { label: string; value: string }[] {
  const m = r.merged;
  const fields = [...new Set(r.extracted_fields)];
  const both = fields.includes("plot.width") && fields.includes("plot.length");
  const out: { label: string; value: string }[] = [];
  if (both) out.push({ label: "Plot", value: `${m.plot.width} × ${m.plot.length} ${m.plot.unit ?? ""}`.trim() });
  for (const f of fields) {
    if (both && (f === "plot.width" || f === "plot.length")) continue;
    if (f === "plot.unit" || (f === "plot.road_sides" && m.plot.road_sides.length <= 1)) continue;
    if (f === "building.parking" && m.building.parking) {
      out.push({ label: "Car parking", value: m.building.parking_required ? "Yes, must have" : "If it fits" });
      continue;
    }
    out.push({ label: fieldLabel(f), value: showValue(f, get(m, f), m.plot.unit) });
  }
  return out;
}

/**
 * Natural-language brief → the form. Pressing Extract applies what was read straight away; values you had typed
 * that the description changed are listed with a "Keep mine" button.
 */
export function PromptPanel({ req, onApply }: {
  req: RequirementsInput;
  onApply: (next: RequirementsInput) => void;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ParseResponse | null>(null);
  const [kept, setKept] = useState<Set<string>>(new Set());
  const [external, setExternal] = useState<string | null>(null);

  useEffect(() => {
    // tell the user up front when their text will be sent to a hosted provider
    api.capabilities()
      .then((c) => setExternal(c.llm.chain?.find((p) => p.available && p.external) ? "OpenAI" : null))
      .catch(() => setExternal(null));
  }, []);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.parse(text, req);
      setResult(r);
      setKept(new Set());
      onApply(r.merged);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not read the description.");
    } finally {
      setBusy(false);
    }
  };

  const keep = (c: FieldConflict, mine: boolean) => {
    onApply(restoreField(req, c.field, mine ? c.form_value : c.prompt_value, mine ? "user_form" : "parsed_prompt"));
    setKept((k) => {
      const n = new Set(k);
      if (mine) n.add(c.field);
      else n.delete(c.field);
      return n;
    });
  };

  const items = result ? filledItems(result) : [];
  const overridden = result?.overridden ?? [];

  return (
    <div className="card p-4">
      <div className="flex items-center gap-2">
        <Sparkles className="h-4 w-4 text-accent" aria-hidden />
        <h3 className="flex items-center gap-1.5 text-sm font-semibold">Describe it in your own words <InfoButton topic="describe" /></h3>
      </div>
      <p className="mt-1 text-xs text-muted">
        Press Extract and the form fills itself in. Anything you had typed that changes is listed, so you can keep yours.
      </p>
      {external && (
        <p className="mt-1 text-xs text-muted">
          Your description is sent to {external} only to read the requirements; plans are generated on this server.
        </p>
      )}
      <textarea
        className="input mt-3 h-36 resize-y py-2.5 leading-relaxed"
        maxLength={4000}
        placeholder={EXAMPLE}
        value={text}
        onChange={(e) => setText(e.target.value)}
        aria-label="Describe your house"
      />
      <div className="mt-2 flex items-center justify-between gap-2">
        <button className="text-xs font-medium text-accent hover:underline" onClick={() => setText(EXAMPLE)} type="button">Use example</button>
        <Button size="sm" icon={<Wand2 className="h-3.5 w-3.5" />} loading={busy} disabled={text.trim().length < 3} onClick={run}>
          Extract requirements
        </Button>
      </div>
      {error && <div className="mt-3"><Alert tone="bad" title="Extraction failed">{error}</Alert></div>}
      {result && (
        <div className="mt-4 space-y-3" aria-live="polite">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <Badge tone={result.llm_status === "used" ? "accent" : "neutral"}>
              {result.llm_status !== "used" ? "Offline parser" : `${result.provider === "openai" ? "OpenAI" : "Local AI"} · ${result.model}`}
            </Badge>
            {result.filled_fields?.length > 0 && <Badge tone="warn">{result.filled_fields.length} filled by offline parser</Badge>}
          </div>
          {items.length > 0 ? (
            <Alert tone="ok" title="Filled in the form">
              <ul className="mt-1 space-y-0.5">
                {items.map((it) => (
                  <li key={it.label}><span className="font-medium text-ink">{it.label}:</span> {it.value}</li>
                ))}
              </ul>
            </Alert>
          ) : (
            <Alert tone="warn" title="Nothing could be read">
              Mention the plot size (for example 30x40 ft), the road side, the number of floors and the rooms you want.
            </Alert>
          )}
          {overridden.length > 0 && (
            <div className="rounded-lg border border-warn/30 bg-warn/5 p-3">
              <p className="text-[13px] font-semibold text-warn">Changed from what you typed</p>
              <ul className="mt-2 space-y-2.5">
                {overridden.map((c) => {
                  const mine = kept.has(c.field);
                  return (
                    <li key={c.field} className="flex items-start justify-between gap-3 text-xs">
                      <span className="min-w-0">
                        <span className="block font-medium text-ink">{fieldLabel(c.field)}</span>
                        <span className="text-muted">
                          {mine ? "Kept yours: " : "Now: "}
                          <b className="font-medium text-ink">{showValue(c.field, mine ? c.form_value : c.prompt_value, req.plot.unit)}</b>
                          {" · "}{mine ? "description said " : "you had "}{showValue(c.field, mine ? c.prompt_value : c.form_value, req.plot.unit)}
                        </span>
                      </span>
                      <Button size="sm" variant="secondary" icon={<Undo2 className="h-3 w-3" />} onClick={() => keep(c, !mine)}>
                        {mine ? "Use description" : "Keep mine"}
                      </Button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
          {result.notes.length > 0 && (
            <ul className="space-y-1 text-xs text-muted">
              {result.notes.map((n) => <li key={n}>• {n}</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
