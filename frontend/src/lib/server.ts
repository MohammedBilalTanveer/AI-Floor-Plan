// Backend wake-up tracking. On a free hosting plan the API server sleeps after ~15 minutes without
// traffic and takes 30–60 s to start again. Before talking to a server that may be asleep, the app
// pings /health until it answers, and the UI shows why it is waiting (see ServerWakeGate).

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") || "/api/v1";

/** Explain "hosted on a free plan" while waiting. On by default in production builds; VITE_FREE_HOSTING overrides. */
const flag = import.meta.env.VITE_FREE_HOSTING as string | undefined;
export const FREE_HOSTING = flag ? flag === "true" : import.meta.env.PROD;

export type ServerStatus = "unknown" | "awake" | "waking" | "down";

export const WAKE = {
  /** a server that answered this recently is assumed awake (free plans sleep after 15 min idle) */
  freshMs: 10 * 60_000,
  /** only show the waiting screen if the server has not answered within this time */
  showAfterMs: 1200,
  attemptTimeoutMs: 10_000,
  retryDelayMs: 2500,
  /** give up (and offer a retry button) after this long */
  giveUpMs: 180_000,
  /** typical cold start, used for the progress bar */
  expectedMs: 50_000,
};

let status: ServerStatus = "unknown";
let wakingSince = 0;
let lastAnswer = 0;
let waking: Promise<boolean> | null = null;
const listeners = new Set<() => void>();

function setStatus(next: ServerStatus) {
  if (next === status) return;
  status = next;
  listeners.forEach((fn) => fn());
}

export const server = {
  status: () => status,
  wakingSince: () => wakingSince,
  subscribe(fn: () => void) {
    listeners.add(fn);
    return () => {
      listeners.delete(fn);
    };
  },
  /** Any real answer from the API (success or a 4xx error) proves the server is awake. */
  markAnswered() {
    lastAnswer = Date.now();
    setStatus("awake");
  },
  /** A request just failed as if the server were asleep: check again before trusting it. */
  markStale() {
    lastAnswer = 0;
  },
  isFresh: () => status === "awake" && Date.now() - lastAnswer < WAKE.freshMs,
  reset() {
    status = "unknown";
    wakingSince = 0;
    lastAnswer = 0;
    waking = null;
    listeners.forEach((fn) => fn());
  },
};

/** True for responses that mean "the server is not running yet" (proxy errors, or the host's HTML loading page). */
export function looksAsleep(res: Response): boolean {
  if (res.status === 502 || res.status === 503 || res.status === 504) return true;
  return res.ok && (res.headers.get("Content-Type") || "").includes("text/html");
}

async function ping(): Promise<boolean> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), WAKE.attemptTimeoutMs);
  try {
    const res = await fetch(`${BASE}/health`, { signal: ctrl.signal, cache: "no-store", credentials: "same-origin" });
    return !looksAsleep(res) && res.status < 500;
  } catch {
    return false; // network error or timeout: still starting
  } finally {
    clearTimeout(timer);
  }
}

let nudge: (() => void) | null = null;
/** Wait between pings; retryNow() cuts the wait short. */
const pause = (ms: number) =>
  new Promise<void>((resolve) => {
    const t = setTimeout(resolve, ms);
    nudge = () => {
      clearTimeout(t);
      resolve();
    };
  }).finally(() => {
    nudge = null;
  });

/** "Retry now": ping immediately instead of waiting for the next scheduled check. */
export function retryNow(): Promise<boolean> {
  nudge?.();
  return wakeServer();
}

/**
 * Resolve once the API answers (true) or after WAKE.giveUpMs (false). Concurrent callers share one
 * wake-up. The waiting screen appears only if the first answer takes longer than WAKE.showAfterMs.
 */
export function wakeServer(): Promise<boolean> {
  if (server.isFresh()) return Promise.resolve(true);
  waking ??= (async () => {
    const started = Date.now();
    const reveal = setTimeout(() => {
      wakingSince = started;
      setStatus("waking");
    }, status === "down" ? 0 : WAKE.showAfterMs); // a retry after giving up shows progress at once
    try {
      while (Date.now() - started < WAKE.giveUpMs) {
        if (await ping()) {
          server.markAnswered();
          return true;
        }
        await pause(WAKE.retryDelayMs);
      }
      setStatus("down");
      return false;
    } finally {
      clearTimeout(reveal);
    }
  })().finally(() => {
    waking = null;
  });
  return waking;
}
