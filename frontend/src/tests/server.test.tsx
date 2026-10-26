import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ServerWakeGate } from "../components/layout/ServerWakeGate";
import { api } from "../lib/api";
import { looksAsleep, server, WAKE, wakeServer } from "../lib/server";

const DEFAULTS = { ...WAKE };

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}
const healthy = () => json(200, { status: "ok", version: "test" });
const asleep = () => new Response("Bad gateway", { status: 502 });

/** Fake backend that is asleep for the first `sleepyHealthChecks` health checks. */
function mockBackend(sleepyHealthChecks: number, routes: Record<string, () => Response> = {}) {
  let healthChecks = 0;
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    calls.push(url);
    if (url.endsWith("/health")) return ++healthChecks <= sleepyHealthChecks ? asleep() : healthy();
    for (const [suffix, make] of Object.entries(routes)) if (url.endsWith(suffix)) return make();
    return json(404, { error: { code: "NOT_FOUND", message: "x" } });
  }));
  return calls;
}

beforeEach(() => {
  server.reset();
  // fast timings so the tests run in milliseconds
  Object.assign(WAKE, { showAfterMs: 30, retryDelayMs: 10, attemptTimeoutMs: 200, giveUpMs: 400 });
});
afterEach(() => {
  Object.assign(WAKE, DEFAULTS);
  vi.unstubAllGlobals();
});

describe("detecting a sleeping server", () => {
  it("treats proxy errors and an HTML loading page as asleep, real API answers as awake", () => {
    expect(looksAsleep(new Response("", { status: 502 }))).toBe(true);
    expect(looksAsleep(new Response("", { status: 503 }))).toBe(true);
    expect(looksAsleep(new Response("", { status: 504 }))).toBe(true);
    expect(looksAsleep(new Response("<html>waking</html>", { status: 200, headers: { "Content-Type": "text/html" } }))).toBe(true);
    expect(looksAsleep(healthy())).toBe(false);
    expect(looksAsleep(json(401, {}))).toBe(false);
  });
});

describe("wakeServer", () => {
  it("answers at once without showing the waiting screen when the server is awake", async () => {
    mockBackend(0);
    const seen: string[] = [];
    const off = server.subscribe(() => seen.push(server.status()));
    expect(await wakeServer()).toBe(true);
    off();
    expect(seen).toEqual(["awake"]);
  });

  it("keeps checking until a sleeping server answers", async () => {
    const calls = mockBackend(4);
    expect(await wakeServer()).toBe(true);
    expect(server.status()).toBe("awake");
    expect(calls.filter((u) => u.endsWith("/health"))).toHaveLength(5);
  });

  it("gives up after the time limit", async () => {
    mockBackend(Infinity);
    expect(await wakeServer()).toBe(false);
    expect(server.status()).toBe("down");
  });
});

describe("API requests", () => {
  it("wait for the server and retry once when a request hits it while asleep", async () => {
    let projectCalls = 0;
    mockBackend(0, { "/projects": () => (++projectCalls === 1 ? asleep() : json(200, [])) });
    expect(await api.projects()).toEqual([]);
    expect(projectCalls).toBe(2);
  });
});

describe("ServerWakeGate", () => {
  it("shows the waking screen, then continues to the page by itself", async () => {
    // asleep until the waiting screen has been seen, and no giving up meanwhile: on a busy machine the test
    // may only look after a few hundred milliseconds
    Object.assign(WAKE, { giveUpMs: 10_000 });
    mockBackend(Infinity);
    render(<ServerWakeGate><p>Landing page</p></ServerWakeGate>);
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByText(/Starting the server/)).toBeInTheDocument();
    mockBackend(0);
    expect(await screen.findByText("Server is awake", {}, { timeout: 3000 })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument(), { timeout: 3000 });
    expect(screen.getByText("Landing page")).toBeInTheDocument();
  });

  it("never flashes the screen when the server answers quickly", async () => {
    mockBackend(0);
    render(<ServerWakeGate><p>Landing page</p></ServerWakeGate>);
    await waitFor(() => expect(server.status()).toBe("awake"));
    await new Promise((r) => setTimeout(r, WAKE.showAfterMs + 20));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("offers a retry when the server does not wake up", async () => {
    mockBackend(Infinity);
    render(<ServerWakeGate><p>Landing page</p></ServerWakeGate>);
    expect(await screen.findByText(/didn’t wake up/, {}, { timeout: 3000 })).toBeInTheDocument();
    mockBackend(0);
    fireEvent.click(screen.getByRole("button", { name: /Try again/ }));
    // several polls at test speed: allow for a busy machine, as the other waits here do
    expect(await screen.findByText("Server is awake", {}, { timeout: 3000 })).toBeInTheDocument();
  });
});
