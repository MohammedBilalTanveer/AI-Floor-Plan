// Picking a finish: the catalogue's swatches for a slot (its usual kinds of finish first), any other finish behind
// "More finishes", and a custom paint colour with its sheen.

import { type CSSProperties, useMemo, useState } from "react";
import { cx } from "../../../components/ui";
import { TEXTURE_META } from "../assets";
import { baseSpec } from "../materials";
import type { MaterialKey } from "../model";
import { type MaterialToken, paintToken, type TokenCategory, tokenLabel, tokenOf, TOKENS } from "../design/catalog";

const CATEGORY_NAMES: Record<TokenCategory, string> = {
  paint: "Paint", tile: "Tiles", wood: "Wood", stone: "Marble and granite", metal: "Metal", glass: "Glass", fabric: "Fabric",
  concrete: "Concrete", brick: "Brick", terracotta: "Terracotta",
};

const assetUrl = (path: string) => `${import.meta.env.BASE_URL ?? "/"}${path.replace(/^\//, "")}`;

/** How a finish looks in a swatch: its colour, and the photo of its texture where it has one (a scan shown as it is,
 * or tinted by the finish's colour for paints and fabrics that take the pattern only). */
type Look = Pick<MaterialToken, "color" | "tex" | "texColor" | "plain" | "opacity">;

export function swatchStyle(t: Look | null | undefined, px: number): CSSProperties {
  if (!t) return { background: "repeating-linear-gradient(45deg,#ddd 0 4px,#f4f4f4 4px 8px)" };
  const meta = t.tex && !t.plain ? TEXTURE_META[t.tex] : undefined;
  const opacity = t.opacity !== undefined ? Math.max(0.35, t.opacity) : 1;
  if (!meta?.maps.diff) return { backgroundColor: t.color, opacity };
  // about 60 cm of the material across the swatch, so a tile shows its joints and a wood its grain
  const tile = Math.max(px, Math.round((px * meta.size[0]) / 0.6));
  return {
    backgroundColor: meta.tint ? t.color : t.texColor ?? "#ffffff",
    backgroundImage: `url("${assetUrl(meta.maps.diff)}")`,
    backgroundSize: `${tile}px ${tile}px`,
    backgroundBlendMode: meta.tint ? "overlay" : t.texColor ? "multiply" : undefined,
    opacity,
  };
}

/** A finish shown as a small square of the material itself; with no finish, the surface's original material
 * (``original``) where it is known. */
export function Swatch({ id, size = "md", className, original }: {
  id: string | null; size?: "sm" | "md" | "lg"; className?: string; original?: MaterialKey;
}) {
  const t: Look | null | undefined = id ? tokenOf(id) : original ? baseSpec(original) : null;
  const px = size === "sm" ? 16 : size === "lg" ? 48 : 36;
  return (
    <span aria-hidden className={cx("inline-block shrink-0 rounded border border-line", size === "sm" ? "h-4 w-4" : size === "lg" ? "h-12 w-12" : "h-9 w-9", className)}
      style={swatchStyle(t, px)} />
  );
}

export function FinishPicker({ categories, value, onPick, label }: {
  /** the kinds of finish that suit the surface (shown first) */
  categories: TokenCategory[];
  value: string | null;
  onPick: (token: string) => void;
  label: string;
}) {
  const [more, setMore] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const [color, setColor] = useState(() => (value && tokenOf(value)?.category === "paint" ? tokenOf(value)!.color : "#d9cfc0"));
  const [sheen, setSheen] = useState<"matte" | "satin" | "gloss">("matte");
  const groups = useMemo(() => {
    const by = new Map<TokenCategory, MaterialToken[]>();
    for (const t of TOKENS) {
      const usual = categories.includes(t.category);
      if (!usual && !more) continue;
      by.set(t.category, [...(by.get(t.category) ?? []), t]);
    }
    const order = [...categories, ...(Object.keys(CATEGORY_NAMES) as TokenCategory[]).filter((c) => !categories.includes(c))];
    return order.filter((c) => by.has(c)).map((c) => ({ category: c, tokens: by.get(c)! }));
  }, [categories, more]);
  const shown = hover ?? value;
  return (
    <div className="space-y-2.5" role="group" aria-label={`Finishes for ${label}`}>
      {groups.map((g) => (
        <div key={g.category}>
          <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted">{CATEGORY_NAMES[g.category]}</p>
          <div className="grid grid-cols-4 gap-1.5">
            {g.tokens.map((t) => {
              const on = value === t.id;
              return (
                <button key={t.id} type="button" onClick={() => onPick(t.id)} title={t.label} aria-label={t.label} aria-pressed={on}
                  onMouseEnter={() => setHover(t.id)} onMouseLeave={() => setHover((h) => (h === t.id ? null : h))}
                  onFocus={() => setHover(t.id)} onBlur={() => setHover((h) => (h === t.id ? null : h))}
                  className={cx("group/sw relative flex min-w-0 flex-col items-stretch gap-1 rounded-lg p-1 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                    on ? "bg-accent-soft ring-2 ring-accent" : "hover:bg-sunken")}>
                  <span aria-hidden className="block aspect-square w-full rounded-md border border-line shadow-inner" style={swatchStyle(t, 64)} />
                  <span className="line-clamp-2 text-[10px] leading-tight text-ink">{t.label}</span>
                  {on && <span aria-hidden className="absolute right-1.5 top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-accent text-[10px] font-bold text-white shadow">✓</span>}
                </button>
              );
            })}
          </div>
        </div>
      ))}
      {shown && (
        <div className="flex items-center gap-2 rounded-lg border border-line bg-sunken/50 p-1.5" aria-live="polite">
          <Swatch id={shown} size="lg" />
          <div className="min-w-0 text-2xs">
            <p className="truncate font-medium text-ink">{tokenLabel(shown)}</p>
            <p className="text-muted">{CATEGORY_NAMES[tokenOf(shown)?.category ?? "paint"]}{hover && hover !== value ? " · click to preview" : value ? " · chosen" : ""}</p>
          </div>
        </div>
      )}
      <button type="button" onClick={() => setMore((m) => !m)} className="text-2xs font-medium text-accent-ink hover:underline">
        {more ? "Show the usual finishes only" : "More finishes"}
      </button>
      {categories.includes("paint") && (
        <form className="flex flex-wrap items-center gap-1.5 border-t border-line pt-2" onSubmit={(e) => { e.preventDefault(); onPick(paintToken(color, sheen)); }}>
          <span className="text-2xs font-medium text-muted">Custom paint</span>
          <input type="color" aria-label="Custom paint colour" value={color} onChange={(e) => setColor(e.target.value)} className="h-8 w-10 cursor-pointer rounded-md border border-line" />
          <select aria-label="Paint sheen" value={sheen} onChange={(e) => setSheen(e.target.value as typeof sheen)} className="h-8 rounded-md border border-line bg-surface px-1.5 text-2xs">
            <option value="matte">Matte</option><option value="satin">Satin</option><option value="gloss">Gloss</option>
          </select>
          <button type="submit" className="h-8 rounded-md border border-line px-2.5 text-2xs font-medium hover:bg-sunken">Use colour</button>
        </form>
      )}
    </div>
  );
}
