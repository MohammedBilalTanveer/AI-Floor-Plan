// Typed API client. Base URL comes from VITE_API_BASE_URL (default: same-origin /api/v1).
import type { DesignResponse,
  AuthResult, Capabilities, EditCommand, Job, ParseResponse, PlanResponse, Project, RequirementsInput,
  RequirementsValidation, LayoutStrategy, VastuRecommendation,
} from "./types";
import { looksAsleep, server, wakeServer } from "./server";

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") || "/api/v1";

export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public status: number,
    public details?: unknown,
    public suggestion?: string | null,
  ) {
    super(message);
  }
}

// ------------------------------------------------------------------ session
// The access token lives only in memory (never in localStorage). The long-lived refresh token is an
// httpOnly cookie the browser sends to /auth/refresh; JavaScript can never read it.
let accessToken: string | null = null;
let onSessionLost: (() => void) | null = null;
let refreshing: Promise<AuthResult | null> | null = null;
const CSRF = { "X-Requested-With": "planwright" };

export const session = {
  set(token: string | null) {
    accessToken = token;
  },
  onLost(fn: (() => void) | null) {
    onSessionLost = fn;
  },
  /** Exchange the refresh cookie for a new access token. Concurrent callers share one request. */
  refresh(): Promise<AuthResult | null> {
    refreshing ??= (async () => {
      if (!server.isFresh()) await wakeServer();
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          const r = await rawRequest<AuthResult>("/auth/refresh", { method: "POST", headers: CSRF }, false);
          accessToken = r.access_token;
          return r;
        } catch (e) {
          // another tab may have just rotated the cookie: wait briefly and try the new one once
          if (attempt === 0 && e instanceof ApiError && e.status === 401) await new Promise((r) => setTimeout(r, 400));
          else return null;
        }
      }
      return null;
    })().finally(() => {
      refreshing = null;
    });
    return refreshing;
  },
};

function authHeaders(): Record<string, string> {
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
}

const RETRYABLE_AUTH = new Set(["TOKEN_EXPIRED", "UNAUTHENTICATED"]);
/** errors that mean the server was asleep or still starting, so the request never reached the app */
const ASLEEP = new Set(["SERVER_WAKING", "BACKEND_UNREACHABLE"]);

/** rawRequest, but first wake a server that may be asleep, and retry once if it was still starting. */
async function awakeRequest<T>(path: string, init: RequestInit & { timeoutMs?: number }, withAuth: boolean): Promise<T> {
  if (!server.isFresh()) await wakeServer();
  try {
    return await rawRequest<T>(path, init, withAuth);
  } catch (e) {
    if (!(e instanceof ApiError) || !ASLEEP.has(e.code)) throw e;
    server.markStale();
    if (!(await wakeServer())) throw e;
    return rawRequest<T>(path, init, withAuth);
  }
}

async function request<T>(path: string, init: RequestInit & { timeoutMs?: number } = {}): Promise<T> {
  try {
    return await awakeRequest<T>(path, init, true);
  } catch (e) {
    if (!(e instanceof ApiError) || e.status !== 401 || !RETRYABLE_AUTH.has(e.code) || path.startsWith("/auth/")) throw e;
    if (await session.refresh()) return rawRequest<T>(path, init, true);
    accessToken = null;
    onSessionLost?.();
    throw e;
  }
}

/** fetch() for non-JSON endpoints (SVG, file exports) with the same token refresh behaviour. */
export async function authFetch(url: string): Promise<Response> {
  if (!server.isFresh()) await wakeServer();
  let res = await fetch(url, { headers: authHeaders(), credentials: "same-origin" });
  if (looksAsleep(res)) server.markStale();
  if (looksAsleep(res) && (await wakeServer())) res = await fetch(url, { headers: authHeaders(), credentials: "same-origin" });
  if (!looksAsleep(res)) server.markAnswered();
  if (res.status === 401 && (await session.refresh())) res = await fetch(url, { headers: authHeaders(), credentials: "same-origin" });
  if (res.status === 401) {
    accessToken = null;
    onSessionLost?.();
  }
  return res;
}

async function rawRequest<T>(path: string, init: RequestInit & { timeoutMs?: number }, withAuth: boolean): Promise<T> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), init.timeoutMs ?? 30000);
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      credentials: "same-origin",
      signal: init.signal ?? ctrl.signal,
      headers: { "Content-Type": "application/json", ...(withAuth ? authHeaders() : {}), ...(init.headers || {}) },
    });
  } catch (e) {
    clearTimeout(timer);
    if ((e as Error).name === "AbortError") throw new ApiError("TIMEOUT", "The server took too long to respond.", 0);
    if (typeof navigator !== "undefined" && !navigator.onLine) throw new ApiError("OFFLINE", "You appear to be offline.", 0);
    throw new ApiError("BACKEND_UNREACHABLE", "Can't reach the planning service. Is the backend running?", 0);
  }
  clearTimeout(timer);
  if (looksAsleep(res)) throw new ApiError("SERVER_WAKING", "The server is still starting up. Please try again in a moment.", res.status);
  server.markAnswered();
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let body: any = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!res.ok) {
    const err = body?.error;
    throw new ApiError(err?.code ?? `HTTP_${res.status}`, err?.message ?? `Request failed (${res.status})`, res.status,
      err?.details, err?.suggestion);
  }
  return body as T;
}

export const api = {
  health: () => request<{ status: string; version: string }>("/health", { timeoutMs: 4000 }),
  capabilities: () => request<Capabilities>("/capabilities", { timeoutMs: 6000 }),
  /** prefer "prompt": the description fills the form and typed values it changed come back in `overridden` */
  parse: (prompt: string, context: RequirementsInput, prefer: "prompt" | "form" = "prompt") =>
    // worst case: OpenAI timeout (20 s) + Ollama timeout (60 s) before the offline parser answers
    request<ParseResponse>("/requirements/parse", { method: "POST", body: JSON.stringify({ prompt, context, prefer }), timeoutMs: 100000 }),
  validate: (req: RequirementsInput, signal?: AbortSignal) =>
    request<RequirementsValidation>("/requirements/validate", { method: "POST", body: JSON.stringify(req), signal }),
  generate: (requirements: RequirementsInput, projectId: string | null, idempotencyKey: string) =>
    request<{ job_id: string; state: string }>("/plans/generate", {
      method: "POST",
      body: JSON.stringify({ requirements, project_id: projectId }),
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  /** A follow-up generation from the same requirements as this job, planned only by the experimental free-placement
   *  proposer. Resolves with the new job; the original job and its plans are untouched. */
  freePlacement: (jobId: string, idempotencyKey: string) =>
    request<{ job_id: string; state: string }>(`/jobs/${jobId}/free-placement`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  /** AI-guided Vastu placement, step 1: a structured strategy for this job's brief (zones, areas, conflicts). The
   *  server talks to the model; no key ever reaches the browser. Works without a key (rules strategy). */
  vastuRecommend: (jobId: string, provider: "auto" | "openai" | "ollama" | "rules" = "auto") =>
    request<VastuRecommendation>(`/jobs/${jobId}/vastu-recommendations`, {
      method: "POST", body: JSON.stringify({ provider }), timeoutMs: 100000,
    }),
  /** Step 2: the user accepted the strategy; the deterministic engine plans it (a follow-up job). */
  vastuGuided: (jobId: string, recommendationId: string, idempotencyKey: string, strategy?: LayoutStrategy) =>
    request<{ job_id: string; state: string; recommendation_id: string }>(`/jobs/${jobId}/ai-vastu-guided`, {
      method: "POST", body: JSON.stringify({ recommendation_id: recommendationId, strategy }),
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  vastuRecommendation: (id: string) => request<VastuRecommendation>(`/vastu-recommendations/${id}`),
  vastuReject: (id: string, reason?: string) =>
    request<VastuRecommendation>(`/vastu-recommendations/${id}/reject`, {
      method: "POST", ...(reason ? { body: JSON.stringify({ reason }) } : {}),
    }),
  vastuFeedback: (id: string, rating: number, comment?: string) =>
    request<{ ok: boolean }>(`/vastu-recommendations/${id}/feedback`, {
      method: "POST", body: JSON.stringify({ rating, comment }),
    }),
  /** Plan the same brief normally (no strategy) so the guided plan can be measured against it: a second job. */
  vastuBaseline: (id: string, idempotencyKey: string) =>
    request<{ job_id: string; state?: string; recommendation_id: string }>(`/vastu-recommendations/${id}/baseline`, {
      method: "POST", headers: { "Idempotency-Key": idempotencyKey },
    }),
  job: (id: string) => request<Job>(`/jobs/${id}`),
  cancelJob: (id: string) => request<{ cancelled: boolean }>(`/jobs/${id}/cancel`, { method: "POST" }),
  plan: (id: string, version?: number) => request<PlanResponse>(`/plans/${id}${version ? `?version=${version}` : ""}`),
  /** the plan's design document (how it looks), separate from its geometry versions */
  design: (id: string) => request<DesignResponse>(`/plans/${id}/design`),
  saveDesign: (id: string, baseDesignVersion: number, planVersion: number, design: unknown) =>
    request<DesignResponse>(`/plans/${id}/design`, {
      method: "PUT", body: JSON.stringify({ base_design_version: baseDesignVersion, plan_version: planVersion, design }),
    }),
  edit: (id: string, baseVersion: number, command: EditCommand, expectLatest = false) =>
    request<PlanResponse>(`/plans/${id}/edits`, {
      method: "POST", body: JSON.stringify({ base_version: baseVersion, command, ...(expectLatest ? { expect_latest: true } : {}) }),
    }),
  /** a new version equal to an earlier one (undo / redo of a geometry edit); refused when the plan moved on */
  restore: (id: string, fromVersion: number, baseVersion: number) =>
    request<PlanResponse>(`/plans/${id}/restore`, { method: "POST", body: JSON.stringify({ from_version: fromVersion, base_version: baseVersion }) }),
  planSvgUrl: (id: string, level: number, version: number, zones = false) =>
    `${BASE}/plans/${id}/svg?level=${level}&version=${version}${zones ? "&zones=true" : ""}`,
  planSvg: async (id: string, level: number, version: number, zones = false): Promise<string> => {
    const res = await authFetch(api.planSvgUrl(id, level, version, zones));
    if (!res.ok) throw new ApiError("SVG_FAILED", "Could not load the drawing.", res.status);
    return res.text();
  },
  exportUrl: (id: string, fmt: string, params: Record<string, string | number | boolean>) => {
    const q = new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)]));
    return `${BASE}/plans/${id}/exports/${fmt}?${q.toString()}`;
  },
  projects: () => request<Project[]>("/projects", { timeoutMs: 6000 }),
  createProject: (name: string, requirements?: RequirementsInput) =>
    request<Project>("/projects", { method: "POST", body: JSON.stringify({ name, requirements }) }),
  renameProject: (id: string, name: string) =>
    request<Project>(`/projects/${id}`, { method: "PATCH", body: JSON.stringify({ name }) }),
  deleteProject: (id: string) => request<void>(`/projects/${id}`, { method: "DELETE" }),

  // ---- auth (the refresh cookie is set/cleared by the server)
  signup: (name: string, email: string, password: string) =>
    request<AuthResult>("/auth/signup", { method: "POST", body: JSON.stringify({ name, email, password }) }),
  login: (email: string, password: string) =>
    request<AuthResult>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  google: (credential: string) =>
    request<AuthResult>("/auth/google", { method: "POST", body: JSON.stringify({ credential }) }),
  logout: () => request<void>("/auth/logout", { method: "POST", headers: CSRF }),
  logoutAll: () => request<void>("/auth/logout-all", { method: "POST" }),
};

/** Download an export as a file, surfacing API errors instead of navigating to a JSON error page. */
export async function downloadExport(url: string): Promise<string> {
  const res = await authFetch(url);
  if (!res.ok) {
    let msg = "Export failed.";
    try {
      msg = (await res.json())?.error?.message ?? msg;
    } catch {
      /* ignore */
    }
    throw new ApiError("EXPORT_FAILED", msg, res.status);
  }
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? "floor-plan";
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 2000);
  return name;
}
