import { Construction } from "lucide-react";
import { notBuiltYet } from "../../lib/houseTypes";
import type { RequirementsInput } from "../../lib/types";
import { Button, cx } from "../../components/ui";
import { InfoButton } from "../../components/help/Help";
import type { Patch } from "./Steps";

/** Things the request asks for that are not drawn yet (usually read from a description), each with a one-click fix. */
export function ComingSoonNotice({ req, patch, className }: { req: RequirementsInput; patch: Patch; className?: string }) {
  const items = notBuiltYet(req);
  if (!items.length) return null;
  const blocking = items.some((i) => i.blocking);
  return (
    <div role="status" className={cx("rounded-xl border p-4", blocking ? "border-warn/40 bg-warn/5" : "border-line bg-sunken/50", className)}>
      <p className={cx("flex items-center gap-2 text-sm font-semibold", blocking ? "text-warn" : "text-ink")}>
        <Construction className="h-4 w-4" aria-hidden />
        {blocking ? "Not available yet — choose what to plan instead" : "Good to know"}
        <InfoButton topic="building-type" />
      </p>
      <ul className="mt-2.5 space-y-3">
        {items.map((it) => (
          <li key={it.id} className="flex flex-wrap items-start justify-between gap-2">
            <span className="min-w-0 text-[13px]">
              <span className="block font-medium text-ink">{it.title}</span>
              <span className="text-xs text-muted">{it.detail}</span>
            </span>
            {it.fix && (
              <Button size="sm" variant="secondary" onClick={() => patch(it.fix!.apply, it.fix!.touched)}>{it.fix.label}</Button>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
