import { Plus, Trash2 } from "lucide-react";
import { outlineArea } from "../../lib/requirements";
import type { RequirementsInput } from "../../lib/types";
import { Button, NumberInput } from "../../components/ui";
import type { Patch } from "./Steps";

/** Small drawing of the outline: road along the bottom, corners numbered in order. */
function Preview({ pts, unit }: { pts: [number, number][]; unit: string }) {
  if (pts.length < 2) return null;
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const w = Math.max(maxx - minx, 1), h = Math.max(maxy - miny, 1);
  const pad = Math.max(w, h) * 0.12;
  // y grows away from the road, so flip it: the road is at the bottom of the drawing
  const P = (p: [number, number]) => `${p[0] - minx},${maxy - p[1]}`;
  return (
    <svg viewBox={`${-pad} ${-pad} ${w + 2 * pad} ${h + 2 * pad}`} className="h-48 w-full rounded-lg border border-line bg-[#FCFBF8]"
      role="img" aria-label={`Plot outline with ${pts.length} corners`}>
      <polygon points={pts.map(P).join(" ")} fill="#EEF6F2" stroke="#0F766E" strokeWidth={Math.max(w, h) / 150} />
      <line x1={-pad * 0.6} x2={w + pad * 0.6} y1={h + pad * 0.55} y2={h + pad * 0.55} stroke="#9AA4AD" strokeWidth={Math.max(w, h) / 90} />
      <text x={w / 2} y={h + pad * 0.95} fontSize={pad * 0.38} textAnchor="middle" fill="#6B7280">ROAD</text>
      {pts.map((p, i) => {
        const [x, y] = P(p).split(",").map(Number);
        return <text key={i} x={x} y={y} dy={-pad * 0.12} fontSize={pad * 0.34} textAnchor="middle" fill="#1F2328">{i + 1}</text>;
      })}
      <text x={w + pad * 0.6} y={-pad * 0.35} fontSize={pad * 0.3} textAnchor="end" fill="#6B7280">{unit}</text>
    </svg>
  );
}

/** Corner points of an irregular plot: x along the road (left to right, standing on the road), y away from it. */
export function OutlineEditor({ req, patch, error }: { req: RequirementsInput; patch: Patch; error?: string }) {
  const pts = req.plot.outline ?? [];
  const u = req.plot.unit ?? "ft";
  const set = (fn: (o: [number, number][]) => [number, number][]) =>
    patch((d) => { d.plot.outline = fn(structuredClone(d.plot.outline ?? [])); }, ["plot.outline"]);
  const area = outlineArea(pts);
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted">
        Go round the plot corner by corner, starting where the road meets the left side.
        <b className="font-medium text-ink"> Across</b> is measured along the road from the left; <b className="font-medium text-ink">Back</b> is the distance from the road.
      </p>
      <div className="grid gap-4 md:grid-cols-[1fr_220px]">
        <ol className="space-y-2" aria-label="Plot corners">
          {pts.map((p, i) => (
            <li key={i} className="grid grid-cols-[1.5rem_1fr_1fr_auto] items-center gap-2">
              <span className="text-xs font-semibold text-muted">{i + 1}</span>
              <NumberInput aria-label={`Corner ${i + 1} across`} value={p[0]} suffix={u}
                onChange={(v) => set((o) => { o[i] = [v ?? 0, o[i][1]]; return o; })} />
              <NumberInput aria-label={`Corner ${i + 1} back`} value={p[1]} suffix={u}
                onChange={(v) => set((o) => { o[i] = [o[i][0], v ?? 0]; return o; })} />
              <button type="button" aria-label={`Remove corner ${i + 1}`} disabled={pts.length <= 3}
                className="rounded-md border border-line p-1.5 text-muted hover:text-bad disabled:opacity-40"
                onClick={() => set((o) => o.filter((_, j) => j !== i))}><Trash2 className="h-3.5 w-3.5" /></button>
            </li>
          ))}
          <li>
            <Button size="sm" variant="secondary" icon={<Plus className="h-3.5 w-3.5" />}
              onClick={() => set((o) => [...o, o.length ? [o[o.length - 1][0], o[o.length - 1][1]] : [0, 0]])}>
              Add corner
            </Button>
          </li>
        </ol>
        <div className="space-y-1">
          <Preview pts={pts} unit={u} />
          {area > 0 && <p className="text-xs text-muted">Plot area: <b className="font-medium text-ink">{area.toLocaleString(undefined, { maximumFractionDigits: 0 })} {u}²</b></p>}
        </div>
      </div>
      {error && <p className="text-xs font-medium text-bad" role="alert">{error}</p>}
      <p className="text-xs text-muted">The house is planned in the largest rectangle that fits inside the plot after setbacks; the rest stays open.</p>
    </div>
  );
}
