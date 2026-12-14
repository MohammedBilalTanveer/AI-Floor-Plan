// Saving the design: loaded from the server, saved a moment after a change against the version it was made on,
// undo and redo saved too, a newer save elsewhere reported (never overwritten), and a reload brings back what was saved.

import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import demo from "../fixtures/demo.json";
import { api, ApiError } from "../lib/api";
import { emptyDesign, setSlot, type DesignDocument } from "../features/viewer3d/design/document";
import { useDesign } from "../features/viewer3d/design/useDesign";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;

/** A server that keeps one design and its version, as the API does. */
function fakeServer(initial: DesignDocument = emptyDesign()) {
  const server = { design: initial, version: 1, saves: [] as { base: number; design: DesignDocument }[], conflict: false };
  vi.spyOn(api, "design").mockImplementation(async () => ({ design: structuredClone(server.design), design_version: server.version }) as never);
  vi.spyOn(api, "saveDesign").mockImplementation(async (_id, base, _pv, design) => {
    if (server.conflict || base !== server.version) throw new ApiError("DESIGN_CONFLICT", "stale", 409);
    server.design = structuredClone(design as DesignDocument);
    server.version += 1;
    server.saves.push({ base, design: server.design });
    return { design: structuredClone(server.design), design_version: server.version } as never;
  });
  return server;
}

const wallPaint = (d: DesignDocument) => d.building.slots?.exteriorWall ?? null;

afterEach(() => vi.restoreAllMocks());

describe("saving the design", () => {
  it("loads, saves a change against the version it was made on, and reloads what was saved", async () => {
    const server = fakeServer();
    const { result, unmount } = renderHook(() => useDesign("p1", 1, plan));
    await waitFor(() => expect(result.current.saveState).toBe("saved"));
    act(() => result.current.change((d) => setSlot(d, { kind: "building" }, "exteriorWall", "paint-sage"), "Outside walls: Sage"));
    expect(wallPaint(result.current.shown)).toBe("paint-sage"); // on screen at once
    expect(result.current.saveState).toBe("unsaved");
    await waitFor(() => expect(result.current.saveState).toBe("saved"), { timeout: 3000 });
    expect(server.saves).toHaveLength(1);
    expect(server.saves[0].base).toBe(1);
    expect(wallPaint(server.design)).toBe("paint-sage");
    unmount();

    // a fresh page: the saved design comes back
    const again = renderHook(() => useDesign("p1", 1, plan));
    await waitFor(() => expect(again.result.current.saveState).toBe("saved"));
    expect(wallPaint(again.result.current.shown)).toBe("paint-sage");
    expect(again.result.current.designVersion).toBe(2);
    expect(again.result.current.canUndo).toBe(false); // the history is this visit's
  });

  it("saves undo and redo too", async () => {
    const server = fakeServer();
    const { result } = renderHook(() => useDesign("p1", 1, plan));
    await waitFor(() => expect(result.current.saveState).toBe("saved"));
    act(() => result.current.change((d) => setSlot(d, { kind: "building" }, "exteriorWall", "paint-sage"), "Sage"));
    await waitFor(() => expect(server.saves).toHaveLength(1), { timeout: 3000 });
    act(() => result.current.undo());
    expect(wallPaint(result.current.shown)).toBeNull();
    expect(result.current.lastLabel).toBe("Undid: Sage");
    await waitFor(() => expect(server.saves).toHaveLength(2), { timeout: 3000 });
    expect(wallPaint(server.design)).toBeNull();
    act(() => result.current.redo());
    await waitFor(() => expect(server.saves).toHaveLength(3), { timeout: 3000 });
    expect(wallPaint(server.design)).toBe("paint-sage");
  });

  it("previews without saving, and saves only what is applied", async () => {
    const server = fakeServer();
    const { result } = renderHook(() => useDesign("p1", 1, plan));
    await waitFor(() => expect(result.current.saveState).toBe("saved"));
    act(() => result.current.preview(setSlot(result.current.doc, { kind: "building" }, "exteriorWall", "paint-ivory")));
    expect(result.current.previewing).toBe(true);
    expect(wallPaint(result.current.shown)).toBe("paint-ivory");
    expect(wallPaint(result.current.doc)).toBeNull();
    act(() => result.current.preview(null));
    expect(wallPaint(result.current.shown)).toBeNull();
    await new Promise((r) => setTimeout(r, 900));
    expect(server.saves).toHaveLength(0);
  });

  it("reports a newer save made elsewhere instead of overwriting it", async () => {
    const server = fakeServer();
    const { result } = renderHook(() => useDesign("p1", 1, plan));
    await waitFor(() => expect(result.current.saveState).toBe("saved"));
    server.conflict = true;
    act(() => result.current.change((d) => setSlot(d, { kind: "building" }, "exteriorWall", "paint-sage"), "Sage"));
    await waitFor(() => expect(result.current.saveState).toBe("conflict"), { timeout: 3000 });
    expect(result.current.saveError).toMatch(/another tab or on another device/);
    expect(server.saves).toHaveLength(0);
    // reloading takes the server's design
    server.conflict = false;
    act(() => result.current.reload());
    await waitFor(() => expect(result.current.saveState).toBe("saved"));
    expect(wallPaint(result.current.shown)).toBeNull();
  });

  it("keeps the demo's design in the browser only, and says so", async () => {
    const load = vi.spyOn(api, "design");
    const save = vi.spyOn(api, "saveDesign");
    const { result } = renderHook(() => useDesign("demo", 1, plan, true));
    expect(result.current.saveState).toBe("local");
    act(() => result.current.change((d) => setSlot(d, { kind: "building" }, "exteriorWall", "paint-sage"), "Sage"));
    await new Promise((r) => setTimeout(r, 900));
    expect(load).not.toHaveBeenCalled();
    expect(save).not.toHaveBeenCalled();
    expect(wallPaint(result.current.shown)).toBe("paint-sage");
  });
});
