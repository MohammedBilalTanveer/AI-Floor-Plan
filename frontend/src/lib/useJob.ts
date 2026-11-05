import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import type { Job } from "./types";

const TERMINAL = new Set(["completed", "needs_clarification", "failed", "cancelled"]);

/** Poll a generation job until it reaches a terminal state (backend job state is the source of truth). */
export function useJob(jobId: string | undefined) {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const timer = useRef<number>();

  useEffect(() => {
    if (!jobId) return;
    let alive = true;
    let failures = 0;
    const tick = async () => {
      try {
        const j = await api.job(jobId);
        if (!alive) return;
        failures = 0;
        setJob(j);
        setError(null);
        if (!TERMINAL.has(j.state)) timer.current = window.setTimeout(tick, 700);
        // a finished job may still be checking changes that would meet Vastu better: keep listening, more slowly
        else if (j.result?.vastu_alternatives_pending) timer.current = window.setTimeout(tick, 2500);
      } catch (e) {
        if (!alive) return;
        failures += 1;
        setError(e instanceof ApiError ? e : new ApiError("UNKNOWN", "Lost contact with the server.", 0));
        if (failures < 20 && !(e instanceof ApiError && e.status === 404)) timer.current = window.setTimeout(tick, 1500);
      }
    };
    tick();
    return () => {
      alive = false;
      window.clearTimeout(timer.current);
    };
  }, [jobId]);

  return { job, error, terminal: job ? TERMINAL.has(job.state) : false };
}
