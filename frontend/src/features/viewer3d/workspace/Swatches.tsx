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
  return (
    <div className="space-y-2" role="group" aria-label={`Finishes for ${label}`}>
      {groups.map((g) => (
        <div key={g.category}>
          <p className="mb-1 text-2xs font-medium text-muted">{CATEGORY_NAMES[g.category]}</p>
          <div className="flex flex-wrap gap-1">
            {g.tokens.map((t) => (
              <button key={t.id} type="button" onClick={() => onPick(t.id)} title={t.label} aria-label={t.label} aria-pressed={value === t.id}
                onMouseEnter={() => setHover(t.id)} onMouseLeave={() => setHover((h) => (h === t.id ? null : h))}
                onFocus={() => setHover(t.id)} onBlur={() => setHover((h) => (h === t.id ? null : h))}
                className={cx("rounded-md p-0.5", value === t.id ? "ring-2 ring-accent" : "hover:ring-1 hover:ring-line")}>
                <Swatch id={t.id} />
              </button>
            ))}
          </div>
        </div>
      ))}
      {(hover ?? value) && (
        <div className="flex items-center gap-2 rounded-md border border-line bg-sunken/50 p-1.5" aria-live="polite">
          <Swatch id={hover ?? value} size="lg" />
          <div className="min-w-0 text-2xs">
            <p className="truncate font-medium text-ink">{tokenLabel(hover ?? value)}</p>
            <p className="text-muted">{CATEGORY_NAMES[tokenOf((hover ?? value)!)?.category ?? "paint"]}{hover && hover !== value ? " · click to use" : value ? " · in use" : ""}</p>
          </div>
        </div>
      )}
      <button type="button" onClick={() => setMore((m) => !m)} className="text-2xs font-medium text-accent hover:underline">
        {more ? "Show the usual finishes only" : "More finishes"}
      </button>
      {categories.includes("paint") && (
        <form className="flex flex-wrap items-center gap-1.5 border-t border-line pt-2" onSubmit={(e) => { e.preventDefault(); onPick(paintToken(color, sheen)); }}>
          <span className="text-2xs font-medium text-muted">Custom paint</span>
          <input type="color" aria-label="Custom paint colour" value={color} onChange={(e) => setColor(e.target.value)} className="h-7 w-9 cursor-pointer rounded border border-line" />
          <select aria-label="Paint sheen" value={sheen} onChange={(e) => setSheen(e.target.value as typeof sheen)} className="rounded border border-line bg-surface px-1 py-1 text-2xs">
            <option value="matte">Matte</option><option value="satin">Satin</option><option value="gloss">Gloss</option>
          </select>
          <button type="submit" className="rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken">Use colour</button>
        </form>
      )}
      {value && <p className="text-2xs text-muted">Chosen: {tokenLabel(value)}</p>}
    </div>
  );
}
