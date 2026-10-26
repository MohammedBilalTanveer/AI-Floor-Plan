// Reference pictures for the plan form's preview, so the choices are easy to picture. The plot, street, floor and
// Vastu sketches are drawn live from what has been entered; the house-type and room-layout pictures are examples that
// Planwright generated and rendered in its own 3D view (public/reference/), never stock photos.

import { useState } from "react";
import { cx } from "../../components/ui";
import type { Direction, HouseType, PlotInput } from "../../lib/types";

const ROT: Record<Direction, number> = { south: 0, west: 90, north: 180, east: -90 }; // road side → turn of the sketch

function Figure({ title, caption, children }: { title: string; caption?: string; children: React.ReactNode }) {
  return (
    <figure className="rounded-xl border border-line bg-sunken/40 p-2">
      <figcaption className="mb-1.5 px-0.5 text-[11px] font-semibold uppercase tracking-[0.1em] text-muted">{title}</figcaption>
      {children}
      {caption && <p className="mt-1.5 px-0.5 text-[11px] leading-snug text-muted">{caption}</p>}
    </figure>
  );
}

/** The preview card beside a form: the pictures of the answers being given, updated as they change. */
/** The pictures beside the plan forms (the Quick plan's live preview, the Advanced form's step pictures). Switched
 * off for now while their design is reworked: turn this back on to show them again; nothing else needs changing. */
export const SHOW_FORM_PICTURES = false;

export function PreviewFrame({ subtitle, children }: { subtitle?: string; children: React.ReactNode }) {
  return (
    <section aria-label="Preview" className="card p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-[13px] font-semibold">How it will look</h2>
        {subtitle && <span className="text-[11px] text-muted">{subtitle}</span>}
      </div>
      <div aria-live="polite" className="mt-3 space-y-3">{children}</div>
    </section>
  );
}

// ---------------------------------------------------------------- the plot, alone or in its street
/** The plot as entered (its proportions, setbacks and corner points), north up, with the road on its side. */
export function PlotSketch({ plot, street = false }: { plot: PlotInput; street?: boolean }) {
  const unit = plot.unit ?? "ft";
  const facing = plot.facing ?? "south";
  const outline = plot.shape === "irregular" && plot.outline && plot.outline.length >= 3 ? plot.outline : null;
  const W = outline ? Math.max(...outline.map((p) => p[0])) || 1 : plot.width || 30;
  const D = outline ? Math.max(...outline.map((p) => p[1])) || 1 : plot.length || 40;
  const known = !!(plot.width && plot.length) || !!outline;
  // local frame: x along the road (left → right seen from the road), y up, road below
  const a = (ROT[facing] * Math.PI) / 180;
  const rot = (x: number, y: number): [number, number] => [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
  const road = Math.max(W, D) * 0.22;
  const gap = Math.max(W, D) * 0.06;
  const span = street ? [W * 3 + gap * 2 + 1, D + road * 1.4] : [W + 2, D + road * 1.2];
  const turned = facing === "east" || facing === "west";
  const [mw, mh] = turned ? [span[1], span[0]] : [span[0], span[1]];
  const s = Math.min(196 / mw, 150 / mh);
  const T = (x: number, y: number): [number, number] => {
    const [rx, ry] = rot(x * s, (y - (street ? road * 0.7 : road * 0.6)) * s);
    return [120 + rx, 96 + ry];
  };
  const poly = (pts: [number, number][]) => pts.map((p) => T(...p).map((v) => v.toFixed(1)).join(",")).join(" ");
  const rect = (x0: number, y0: number, x1: number, y1: number) => poly([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]);
  const plotPts: [number, number][] = outline
    ? outline.map(([x, y]) => [x - W / 2, D / 2 - y])
    : [[-W / 2, -D / 2], [W / 2, -D / 2], [W / 2, D / 2], [-W / 2, D / 2]];
  const sb = plot.setbacks_known && plot.setbacks && !outline ? plot.setbacks : null;
  // which local side each road is on
  const sideOf = (d: Direction): "bottom" | "top" | "left" | "right" => {
    const v: Record<string, [number, number]> = { bottom: [0, 1], top: [0, -1], left: [-1, 0], right: [1, 0] };
    const want: Record<Direction, [number, number]> = { south: [0, 1], north: [0, -1], east: [1, 0], west: [-1, 0] };
    return (Object.keys(v) as ("bottom" | "top" | "left" | "right")[]).find((k) => {
      const [x, y] = rot(...v[k]);
      return Math.abs(x - want[d][0]) < 0.01 && Math.abs(y - want[d][1]) < 0.01;
    })!;
  };
  const roads = [...new Set([facing, ...plot.road_sides])];
  const reach = street ? W * 1.5 + gap + 1 : W / 2 + 1;
  const roadRect = (side: ReturnType<typeof sideOf>) => {
    switch (side) {
      case "bottom": return rect(-reach, D / 2 + gap * 0.5, reach, D / 2 + gap * 0.5 + road);
      case "top": return rect(-reach, -D / 2 - gap * 0.5 - road, reach, -D / 2 - gap * 0.5);
      case "left": return rect(-W / 2 - gap * 0.5 - road, -D / 2 - road * 0.4, -W / 2 - gap * 0.5, D / 2 + road * 0.4 + gap);
      default: return rect(W / 2 + gap * 0.5, -D / 2 - road * 0.4, W / 2 + gap * 0.5 + road, D / 2 + road * 0.4 + gap);
    }
  };
  const [ex, ey] = T(0, D / 2 + gap * 0.5 + road * 0.5);
  const [ix, iy] = T(0, D / 2 - Math.min(D * 0.18, road * 0.6));
  const [dx, dy] = T(-W / 2 - (street ? gap : road * 0.18), 0);
  const fmt = (v: number) => `${Math.round(v * 10) / 10} ${unit}`;
  return (
    <svg viewBox="0 0 240 200" role="img" className="h-auto w-full"
      aria-label={`${street ? "Street view" : "Plot"}: ${known ? `${fmt(W)} along the road, ${fmt(D)} deep` : "size not entered yet"}, road on the ${facing}`}>
      <rect width="240" height="200" fill="rgb(var(--c-surface))" rx="8" />
      {roads.map((d) => (
        <polygon key={d} points={roadRect(sideOf(d))} fill="#6b6e72" />
      ))}
      {street && [-1, 1].map((k) => (
        <polygon key={k} points={rect(k * (W + gap) - W / 2, -D / 2, k * (W + gap) + W / 2, D / 2)} fill="rgb(var(--c-sunken))"
          stroke="rgb(var(--c-line))" strokeWidth="1" />
      ))}
      {street && <polygon points={rect(-W / 2, -D / 2 - gap - D * 0.5, W / 2, -D / 2 - gap)} fill="rgb(var(--c-sunken))" stroke="rgb(var(--c-line))" strokeWidth="1" />}
      <polygon points={poly(plotPts)} fill="rgb(var(--c-accent-soft))" stroke="rgb(var(--c-accent))" strokeWidth="1.6" />
      {sb && (
        <polygon points={rect(-W / 2 + sb.left, -D / 2 + sb.rear, W / 2 - sb.right, D / 2 - sb.front)} fill="rgb(var(--c-accent) / 0.18)"
          stroke="rgb(var(--c-accent))" strokeDasharray="4 3" strokeWidth="1" />
      )}
      {/* the main entrance, from the road */}
      <line x1={ex} y1={ey} x2={ix} y2={iy} stroke="#c2410c" strokeWidth="2" markerEnd="url(#ref-arrow)" />
      <defs>
        <marker id="ref-arrow" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill="#c2410c" />
        </marker>
      </defs>
      {/* the road's name runs along the road */}
      <text x={ex} y={ey + 3} fontSize="8" fontWeight="600" textAnchor="middle" fill="#f4f1ea" stroke="#6b6e72" strokeWidth="3" paintOrder="stroke"
        transform={turned ? `rotate(${facing === "east" ? 90 : -90} ${ex} ${ey})` : undefined}>
        ROAD{known ? ` · ${fmt(W)} frontage` : ""}
      </text>
      {known && !street && <text x={dx} y={dy} fontSize="9" textAnchor="middle" fill="rgb(var(--c-muted))">{fmt(D)}</text>}
      {street && <text x={T(0, 0)[0]} y={T(0, 0)[1] + 3} fontSize="9" fontWeight="600" textAnchor="middle" fill="rgb(var(--c-accent-ink))">Your plot</text>}
      {/* north arrow */}
      <g transform="translate(218,24)">
        <circle r="11" fill="rgb(var(--c-surface))" stroke="rgb(var(--c-line))" />
        <path d="M0,-8 L4,4 L0,1 L-4,4 z" fill="rgb(var(--c-ink))" />
        <text y="-13" fontSize="8" textAnchor="middle" fill="rgb(var(--c-muted))">N</text>
      </g>
    </svg>
  );
}

export function PlotReference({ plot }: { plot: PlotInput }) {
  const sb = plot.setbacks_known && plot.setbacks;
  return (
    <Figure title="Your plot" caption={sb ? "Dashed: where the house can go after the setbacks." : "The whole plot is used until setbacks are entered."}>
      <PlotSketch plot={plot} />
    </Figure>
  );
}

export function StreetReference({ plot }: { plot: PlotInput }) {
  const facing = plot.facing;
  const others = plot.road_sides.filter((d) => d !== facing);
  return (
    <Figure title="On the street"
      caption={facing ? `The road is on the ${facing}${others.length ? ` (and the ${others.join(", ")})` : ""}: the main door (orange) opens from it, north is up.`
        : "Choose the side the road is on."}>
      <PlotSketch plot={plot} street />
    </Figure>
  );
}

// ---------------------------------------------------------------- floors, as an elevation
export function FloorsReference({ storeys, kind, basement, lift }: { storeys: number; kind: HouseType; basement: boolean; lift: boolean }) {
  const stilt = kind === "stilt" || kind === "apartment";
  const many = storeys > 7;
  const shown = many ? 6 : storeys; // ground, two typical, a break, the top
  const h = Math.min(34, 138 / (shown + (basement ? 1 : 0)));
  // centred in the frame, a basement below the ground line
  const ground = (180 - (shown + (basement ? 1 : 0)) * h) / 2 + shown * h;
  const w = kind === "apartment" ? 124 : kind === "twin" ? 130 : 100;
  const x0 = (240 - w) / 2 - 6;
  const labels: string[] = many
    ? ["G", "1", "2", "⋮", String(storeys - 2), String(storeys - 1)]
    : Array.from({ length: storeys }, (_, i) => (i === 0 ? "G" : String(i)));
  const top = ground - shown * h;
  return (
    <Figure title="Floors" caption={`${storeys === 1 ? "Ground only" : `G + ${storeys - 1}`}: ${storeys} storey${storeys > 1 ? "s" : ""}, about ${storeys * 3} m tall${basement ? ", plus a basement" : ""}.`}>
      <svg viewBox="0 0 240 180" role="img" className="h-auto w-full" aria-label={`Elevation sketch: ${storeys} storeys${basement ? " and a basement" : ""}`}>
        <rect width="240" height="180" fill="rgb(var(--c-surface))" rx="8" />
        <line x1="20" x2="220" y1={ground} y2={ground} stroke="rgb(var(--c-muted))" strokeWidth="1.2" />
        {basement && (
          <g>
            <rect x={x0} y={ground} width={w} height={h} fill="rgb(var(--c-sunken))" stroke="rgb(var(--c-line))" />
            <text x={x0 - 8} y={ground + h / 2 + 3} fontSize="9" textAnchor="end" fill="rgb(var(--c-muted))">B</text>
          </g>
        )}
        {labels.map((label, i) => {
          const y = ground - (i + 1) * h;
          if (label === "⋮") {
            return <text key={i} x={x0 + w / 2} y={y + h / 2 + 4} fontSize="12" textAnchor="middle" fill="rgb(var(--c-muted))">⋮</text>;
          }
          const open = stilt && i === 0;
          const windows = Math.max(2, Math.floor(w / 22));
          return (
            <g key={i}>
              {open ? (
                <g>
                  {[0, 1, 2, 3].map((k) => <rect key={k} x={x0 + 2 + (k * (w - 6)) / 3} y={y} width="4" height={h} fill="rgb(var(--c-line))" />)}
                  <rect x={x0 + w * 0.25} y={y + h * 0.45} width={w * 0.3} height={h * 0.4} rx="2" fill="#5f6b73" />
                </g>
              ) : (
                <g>
                  <rect x={x0} y={y} width={w} height={h} fill="#ece6dc" stroke="#b9b2a5" />
                  {Array.from({ length: windows }, (_, k) => (
                    <rect key={k} x={x0 + 6 + (k * (w - 12)) / windows} y={y + h * 0.28} width={(w - 12) / windows - 6} height={h * 0.42} fill="#9fb4bf" />
                  ))}
                </g>
              )}
              <text x={x0 - 8} y={y + h / 2 + 3} fontSize="9" textAnchor="end" fill="rgb(var(--c-muted))">{label}</text>
            </g>
          );
        })}
        <rect x={x0 - 2} y={top - 4} width={w + 4} height="4" fill="#cfc7b9" />
        {lift && <rect x={x0 + w + 2} y={top} width="6" height={ground - top} fill="#9aa0a6" />}
        {many && <text x={x0 + w + 14} y={ground - 3.5 * h} fontSize="8" fill="rgb(var(--c-muted))">floors 1–{storeys - 1}</text>}
        {many && <text x={x0 + w + 14} y={ground - 3.5 * h + 10} fontSize="8" fill="rgb(var(--c-muted))">alike</text>}
      </svg>
    </Figure>
  );
}

// ---------------------------------------------------------------- examples rendered by Planwright
const TYPE_PICTURES: Record<HouseType, string> = {
  independent: "independent", duplex: "duplex", triplex: "triplex", stilt: "stilt",
  flats_per_floor: "flats_per_floor", twin: "twin", apartment: "apartment",
};

/** Two pictures of an example house of this type, generated by Planwright: outside, and inside (cut open). */
export function TypeReference({ kind, label }: { kind: HouseType; label: string }) {
  const [view, setView] = useState<"outside" | "inside">("outside");
  const name = TYPE_PICTURES[kind];
  return (
    <Figure title={label} caption="An example Planwright drew for this type; yours follows your plot and rooms.">
      <div className="mb-1.5 inline-flex rounded-md border border-line bg-surface p-0.5 text-[11px]" role="radiogroup" aria-label="Example view">
        {(["outside", "inside"] as const).map((v) => (
          <button key={v} type="button" role="radio" aria-checked={view === v} onClick={() => setView(v)}
            className={cx("rounded px-2 py-0.5 font-medium", view === v ? "bg-accent text-white" : "text-muted hover:text-ink")}>
            {v === "outside" ? "Outside" : "Inside"}
          </button>
        ))}
      </div>
      <img src={`/reference/${name}-${view}.jpg`} alt={`Example ${label.toLowerCase()}, ${view === "outside" ? "seen from the road" : "cut open to show the rooms"}`}
        loading="lazy" className="aspect-[16/10] w-full rounded-lg bg-sunken object-cover" />
    </Figure>
  );
}

export function PictureReference({ name, title, caption, alt }: { name: string; title: string; caption: string; alt: string }) {
  return (
    <Figure title={title} caption={caption}>
      <img src={`/reference/${name}.jpg`} alt={alt} loading="lazy" className="aspect-[16/10] w-full rounded-lg bg-sunken object-cover" />
    </Figure>
  );
}

/** A floor's rooms: the example closest to the chosen layout. */
export function RoomsReference({ preset }: { preset: string | null }) {
  const name = preset === "1bhk" || preset === "3bhk" ? preset : "2bhk";
  const label = name.toUpperCase();
  return (
    <PictureReference name={`rooms-${name}`} title={`${label} example`} alt={`Example ${label} layout, cut open to show the rooms`}
      caption={`${label}: a hall, kitchen, ${name[0]} bedroom${name[0] === "1" ? "" : "s"} and baths. The planner sizes and arranges them for your plot.`} />
  );
}

// ---------------------------------------------------------------- Vastu directions
const VASTU: [string, string][] = [
  ["NW", "Guests · store"], ["N", "Entrance · living"], ["NE", "Pooja · water"],
  ["W", "Dining · study"], ["C", "Open centre"], ["E", "Entrance · living"],
  ["SW", "Master bedroom"], ["S", "Bedrooms"], ["SE", "Kitchen"],
];

export function VastuReference({ facing, enabled = true }: { facing: Direction | null; enabled?: boolean }) {
  const road = facing ?? "east";
  const band: Record<Direction, [number, number, number, number]> = {
    north: [30, 6, 180, 14], south: [30, 180, 180, 14], east: [214, 30, 14, 150], west: [12, 30, 14, 150],
  };
  const [bx, by, bw, bh] = band[road];
  return (
    <Figure title="Vastu directions" caption={enabled
      ? `Rooms are placed in these zones where the plot allows, north up. Your road is on the ${road}.`
      : "Vastu is off: rooms are placed for size, light and access only. Turn it on to prefer these zones."}>
      <svg viewBox="0 0 240 200" role="img" className={cx("h-auto w-full transition-opacity", !enabled && "opacity-50")}
        aria-label="Vastu grid of nine zones with the preferred rooms">
        <rect width="240" height="200" fill="rgb(var(--c-surface))" rx="8" />
        <rect x={bx} y={by} width={bw} height={bh} fill="#6b6e72" />
        {VASTU.map(([zone, rooms], i) => {
          const x = 32 + (i % 3) * 58;
          const y = 26 + Math.floor(i / 3) * 52;
          return (
            <g key={zone}>
              <rect x={x} y={y} width="56" height="50" fill={zone === "C" ? "rgb(var(--c-sunken))" : "rgb(var(--c-accent-soft))"} stroke="rgb(var(--c-line))" />
              <text x={x + 28} y={y + 20} fontSize="10" fontWeight="700" textAnchor="middle" fill="rgb(var(--c-accent-ink))">{zone}</text>
              {rooms.split(" · ").map((r, k) => (
                <text key={r} x={x + 28} y={y + 32 + k * 9} fontSize="7" textAnchor="middle" fill="rgb(var(--c-muted))">{r}</text>
              ))}
            </g>
          );
        })}
        <text x={road === "east" ? 221 : road === "west" ? 19 : 120} y={road === "north" ? 16 : road === "south" ? 190 : 108} fontSize="7"
          textAnchor="middle" fill="#f4f1ea" transform={road === "east" || road === "west" ? `rotate(-90 ${road === "east" ? 221 : 19} 108)` : undefined}>ROAD</text>
      </svg>
    </Figure>
  );
}
