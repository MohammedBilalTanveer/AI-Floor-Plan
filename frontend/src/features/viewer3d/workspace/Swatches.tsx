// Picking a finish: the catalogue's swatches for a slot (its usual kinds of finish first), any other finish behind
// "More finishes", and a custom paint colour with its sheen.

import { useMemo, useState } from "react";
import { cx } from "../../../components/ui";
import { type MaterialToken, paintToken, type TokenCategory, tokenLabel, tokenOf, TOKENS } from "../design/catalog";

const CATEGORY_NAMES: Record<TokenCategory, string> = {
  paint: "Paint", tile: "Tiles", wood: "Wood", stone: "Marble and granite", metal: "Metal", glass: "Glass", fabric: "Fabric",
  concrete: "Concrete", brick: "Brick", terracotta: "Terracotta",
};

/** A finish shown as a small square of its colour (with a texture hint for textured finishes). */
export function Swatch({ id, size = "md", className }: { id: string | null; size?: "sm" | "md"; className?: string }) {
  const t = id ? tokenOf(id) : null;
  const textured = t && t.tex && !t.plain;
  return (
    <span aria-hidden className={cx("inline-block shrink-0 rounded border border-line", size === "sm" ? "h-4 w-4" : "h-7 w-7", className)}
      style={{
        background: t ? t.color : "repeating-linear-gradient(45deg,#ddd 0 4px,#f4f4f4 4px 8px)",
        backgroundImage: textured ? `linear-gradient(135deg, rgba(255,255,255,.22) 0 25%, transparent 25% 50%, rgba(0,0,0,.08) 50% 75%, transparent 75%)` : undefined,
        backgroundSize: textured ? "8px 8px" : undefined,
        opacity: t?.opacity !== undefined ? Math.max(0.35, t.opacity) : 1,
      }} />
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
                className={cx("rounded-md p-0.5", value === t.id ? "ring-2 ring-accent" : "hover:ring-1 hover:ring-line")}>
                <Swatch id={t.id} />
              </button>
            ))}
          </div>
        </div>
      ))}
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
