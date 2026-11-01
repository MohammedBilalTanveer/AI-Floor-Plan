import type { VastuGap } from "../../lib/types";

/** The Vastu placements a plan does not meet, and those it only partly meets, stated openly next to its score. */
export function VastuGaps({ gaps, limit }: { gaps: VastuGap[]; limit?: number }) {
  if (!gaps.length) {
    return <p className="text-xs font-medium text-ok">Vastu: every placement checked is met.</p>;
  }
  const groups = [
    { key: "not_met", title: "Vastu not met", tone: "text-bad" },
    { key: "partly_met", title: "Vastu partly met", tone: "text-warn" },
  ] as const;
  return (
    <div className="space-y-1.5">
      {groups.map(({ key, title, tone }) => {
        const items = gaps.filter((g) => g.outcome === key);
        if (!items.length) return null;
        const shown = limit ? items.slice(0, limit) : items;
        return (
          <div key={key}>
            <p className={`text-xs font-semibold ${tone}`}>{title} ({items.length})</p>
            <ul className={`list-disc space-y-0.5 pl-4 text-xs ${tone}`}>
              {shown.map((g) => <li key={g.title + g.text}>{g.text}</li>)}
              {items.length > shown.length && <li className="list-none text-muted">and {items.length - shown.length} more (Vastu tab)</li>}
            </ul>
          </div>
        );
      })}
    </div>
  );
}
