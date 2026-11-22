import { FlaskConical, Loader2 } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../../lib/api";
import { uid } from "../../lib/format";
import { Alert, Badge, Button } from "../../components/ui";

/** `plan.generator.family` of a plan the free-placement proposer made. */
export const FREE_PLACE_FAMILY = "free-place";
export const FREE_PLACEMENT_LABEL = "Free placement (experimental)";
export const FREE_PLACEMENT_HELP =
  "The rooms were placed freely on a coarse grid instead of from the usual layout patterns, then sized and checked " +
  "like every other plan. It can find arrangements the usual search does not; the Vastu and score figures are the real " +
  "graded numbers and are not claimed to be better.";

export function isFreePlacement(family: string | null | undefined): boolean {
  return family === FREE_PLACE_FAMILY;
}

/** The badge on every option the free-placement run made. */
export function FreePlacementBadge({ className }: { className?: string }) {
  return (
    <span title={FREE_PLACEMENT_HELP}>
      <Badge tone="warn" className={className}><FlaskConical className="h-3 w-3" /> {FREE_PLACEMENT_LABEL}</Badge>
    </span>
  );
}

/** The opt-in button under a finished generation: starts a follow-up job from the same requirements. */
export function FreePlacementButton({ jobId }: { jobId: string }) {
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const start = async () => {
    setBusy(true);
    setFailed(null);
    try {
      const job = await api.freePlacement(jobId, uid());
      nav(`/jobs/${job.job_id}`);
    } catch (e) {
      setFailed(e instanceof ApiError ? e.message : "Could not start the free-placement run.");
      setBusy(false);
    }
  };
  return (
    <section aria-label="Free placement" className="rounded-lg border border-dashed border-line bg-surface p-4">
      <h3 className="flex items-center gap-2 text-sm font-medium"><FlaskConical className="h-4 w-4 text-warn" /> {FREE_PLACEMENT_LABEL}</h3>
      <p className="mt-1 max-w-2xl text-xs text-muted">
        Want arrangements the usual search does not draw? This places the rooms freely on a coarse grid (it takes up to
        about half a minute for one floor and up to a minute for a house of several floors) and shows the layouts it finds as extra options. They are checked like every other plan; the
        Vastu and score shown are the real numbers, and they may be lower than the options above.
      </p>
      <Button className="mt-3" size="sm" variant="secondary" loading={busy} onClick={start} title={FREE_PLACEMENT_HELP}>
        Explore free-placement layouts (experimental)
      </Button>
      {failed && <p role="alert" className="mt-2 text-xs text-bad">{failed}</p>}
    </section>
  );
}

/** Banner on the page of a free-placement run. */
export function FreePlacementNotice({ running, found, seconds, note }: { running: boolean; found?: number; seconds?: number; note?: string }) {
  return (
    <Alert tone="warn" title={FREE_PLACEMENT_LABEL}>
      {running
        ? <span className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" /> Placing the rooms freely; this takes up to about half a minute for one floor, up to a minute for several.</span>
        : <>
            {found ? `${found} layout${found === 1 ? "" : "s"} found${seconds != null ? ` in ${seconds.toFixed(0)} s` : ""}. ` : ""}
            {note ?? FREE_PLACEMENT_HELP}
          </>}
    </Alert>
  );
}

/** Banner on the result of a narrow house the usual search could not plan, placed freely: says what was relaxed. */
export function NarrowFreeNotice({ note }: { note: string }) {
  return (
    <Alert tone="warn" title="Placed freely on this narrow plot">
      {note}
    </Alert>
  );
}
