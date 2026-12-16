// The 3D workspace's shell (UI upgrade phases 1-4): the plan header and its save state, the panel's collapse and its
// remembered tab, the floor navigator, the toolbar's density, and the shared popover.

import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { useRef, useState } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/ui";
import { Popover } from "../components/ui/studio";
import { Plan3DPage } from "../features/editor/Plan3DPage";
import { densityFor } from "../features/viewer3d/Live3DView";
import type { Storey } from "../features/viewer3d/model";
import { FloorBar, storeyChip } from "../features/viewer3d/workspace/FloorBar";
import { SaveStatus } from "../features/viewer3d/workspace/PlanContextBar";
import { nearestSheetSize, nextSheetSize, SHEET_SHARE, SHEET_TABS_PX } from "../features/viewer3d/workspace/SheetGrip";

const open = () => render(
  <ToastProvider>
    <MemoryRouter initialEntries={["/demo/3d?version=1"]}>
      <Routes><Route path="/demo/3d" element={<Plan3DPage demoMode />} /></Routes>
    </MemoryRouter>
  </ToastProvider>,
);

describe("the plan header", () => {
  it("names the plan, its option and version, and says the demo's changes stay in the tab", async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    const header = screen.getByRole("banner", { name: "Plan" });
    expect(within(header).getByRole("heading", { level: 1 })).toHaveTextContent(/Demo fixture/);
    expect(within(header).getAllByText(/Option A · version 1/).length).toBeGreaterThan(0);
    expect(within(header).getAllByRole("status")[0]).toHaveTextContent("Demo · changes stay in this tab");
    expect(within(header).getByRole("link", { name: "2D plan" })).toHaveAttribute("href", "/demo?version=1");
    expect(within(header).getByRole("link", { name: "Back to the 2D plan" })).toHaveAttribute("href", "/demo?version=1");
  });

  it("shows each save state in words and an icon, with Retry and Reload where they help", () => {
    const retry = vi.fn();
    const reload = vi.fn();
    const at = (state: Parameters<typeof SaveStatus>[0]["state"], online = true) =>
      render(<SaveStatus state={state} online={online} onRetry={retry} onReload={reload} />);
    const words: [Parameters<typeof SaveStatus>[0]["state"], RegExp][] = [
      ["saved", /All changes saved/], ["saving", /Saving…/], ["unsaved", /Unsaved changes/], ["loading", /Loading the design/],
      ["failed", /Not saved/], ["conflict", /Changed elsewhere/], ["local", /Demo · changes stay in this tab/],
    ];
    for (const [state, re] of words) {
      const { unmount } = at(state);
      expect(screen.getByRole("status")).toHaveTextContent(re);
      unmount();
    }
    const f = at("failed");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledOnce();
    f.unmount();
    const c = at("conflict");
    fireEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(reload).toHaveBeenCalledOnce();
    c.unmount();
    // offline never claims the changes are saved
    at("unsaved", false);
    expect(screen.getByRole("status")).toHaveTextContent(/Offline · changes will save when you reconnect/);
  });
});

describe("the customise panel", () => {
  it("folds away on a wide screen and comes back, remembering that and its tab", async () => {
    const first = open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    const wrap = () => screen.getByRole("complementary", { name: "Customise" }).parentElement!;
    expect(wrap().className).toContain("xl:block");
    fireEvent.click(screen.getByRole("button", { name: "Hide the customise panel" }));
    expect(wrap().className).not.toContain("xl:block");
    expect(wrap().className).toMatch(/(^|\s)hidden(\s|$)/);
    fireEvent.click(screen.getByRole("tab", { name: "Exterior" }));
    first.unmount();
    // opened again: still folded away, on the tab it was left on
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    expect(screen.getByRole("button", { name: "Show the customise panel" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("tab", { name: "Exterior" })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("button", { name: "Show the customise panel" }));
    expect(wrap().className).toContain("xl:block");
  });
});

describe("the panel as a phone's sheet", () => {
  it("settles a drag at the nearest size, closes when dragged below its tabs, and steps up on a tap", () => {
    const total = 500;
    expect(SHEET_SHARE.half! * total).toBeLessThan(total / 2 + 1); // never more than half the screen to start with
    expect(nearestSheetSize(SHEET_TABS_PX + 10, total)).toBe("tabs");
    expect(nearestSheetSize(240, total)).toBe("half");
    expect(nearestSheetSize(420, total)).toBe("full");
    expect(nearestSheetSize(20, total)).toBeNull();
    expect([nextSheetSize("tabs"), nextSheetSize("half"), nextSheetSize("full")]).toEqual(["half", "full", "half"]);
  });

  it("keeps the save state as a named icon in the phone's bar", () => {
    render(<SaveStatus state="saved" online onRetry={() => undefined} onReload={() => undefined} compact />);
    const s = screen.getByRole("status");
    expect(s).toHaveTextContent("All changes saved");
    expect(s).toHaveAttribute("title", "All changes saved");
  });
});

describe("the floor navigator", () => {
  const storeys = (n: number, repeated = 0): Storey[] => Array.from({ length: n }, (_, i) => ({
    storey: i, level: i <= repeated ? 0 : i, source: i <= repeated ? 0 : i, name: `s${i}`, elevation: i * 3,
  }));

  it("names the floors, moves the focus by click and arrow keys, and switches what is shown", () => {
    const Harness = () => {
      const [focus, setFocus] = useState(0);
      const [view, setView] = useState<"all" | "upto" | "current" | "explode">("all");
      return <FloorBar storeys={storeys(3)} focus={focus} onFocus={setFocus} view={view} onView={setView} />;
    };
    render(<Harness />);
    const floors = screen.getByRole("radiogroup", { name: "Floor in focus" });
    expect(within(floors).getAllByRole("radio").map((r) => r.textContent)).toEqual(["Second", "First", "Ground"]);
    expect(within(floors).getByRole("radio", { name: "Ground floor" })).toHaveAttribute("aria-checked", "true");
    fireEvent.click(within(floors).getByRole("radio", { name: "Floor 1" }));
    expect(within(floors).getByRole("radio", { name: "Floor 1" })).toHaveAttribute("aria-checked", "true");
    within(floors).getByRole("radio", { name: "Floor 1" }).focus();
    fireEvent.keyDown(floors, { key: "ArrowLeft" });
    expect(within(floors).getByRole("radio", { name: "Floor 2" })).toHaveAttribute("aria-checked", "true");
    const shown = screen.getByRole("radiogroup", { name: "Floors shown" });
    fireEvent.click(within(shown).getByRole("radio", { name: "Explode" }));
    expect(within(shown).getByRole("radio", { name: "Explode" })).toHaveAttribute("aria-checked", "true");
  });

  it("marks a repeated typical floor as linked, and lists many floors instead of chips", () => {
    const { unmount } = render(<FloorBar storeys={storeys(3, 2)} focus={1} onFocus={() => {}} view="all" onView={() => {}} />);
    expect(screen.getByText(/typical floor ×3/)).toBeInTheDocument();
    unmount();
    const onFocus = vi.fn();
    render(<FloorBar storeys={storeys(9)} focus={0} onFocus={onFocus} view="all" onView={() => {}} />);
    expect(screen.queryByRole("radiogroup", { name: "Floor in focus" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox", { name: "Floor in focus" }), { target: { value: "7" } });
    expect(onFocus).toHaveBeenCalledWith(7);
    expect([storeyChip(-1), storeyChip(0), storeyChip(2), storeyChip(8)]).toEqual(["Basement", "Ground", "Second", "Floor 8"]);
  });
});

describe("the viewport toolbar", () => {
  it("shows every label on a wide viewer, the active mode's on a laptop, and a list below that", () => {
    expect(densityFor(1500)).toBe("full");
    expect(densityFor(1000)).toBe("compact");
    expect(densityFor(500)).toBe("narrow");
  });

  it("closes a popover on Escape and on a click outside, not on a click inside", () => {
    const Harness = () => {
      const [open, setOpen] = useState(true);
      const anchor = useRef<HTMLButtonElement>(null);
      return (
        <div>
          <button ref={anchor} type="button" onClick={() => setOpen((v) => !v)}>Show</button>
          <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} label="What to show"><button type="button">Roof</button></Popover>
          <p>outside</p>
        </div>
      );
    };
    render(<Harness />);
    fireEvent.pointerDown(screen.getByRole("button", { name: "Roof" }));
    expect(screen.getByRole("group", { name: "What to show" })).toBeInTheDocument();
    act(() => { fireEvent.keyDown(document, { key: "Escape" }); });
    expect(screen.queryByRole("group", { name: "What to show" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show" }));
    expect(screen.getByRole("group", { name: "What to show" })).toBeInTheDocument();
    fireEvent.pointerDown(screen.getByText("outside"));
    expect(screen.queryByRole("group", { name: "What to show" })).not.toBeInTheDocument();
  });
});

describe("the panel tabs and the shared scope", () => {
  it("moves between tabs with the arrow keys, and keeps one Apply to scope for Themes, Interior and Exterior", async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    const tabs = screen.getByRole("tablist", { name: "Customise" });
    const themes = within(tabs).getByRole("tab", { name: "Themes" });
    expect(themes).toHaveAttribute("tabindex", "0");
    expect(within(tabs).getByRole("tab", { name: "Interior" })).toHaveAttribute("tabindex", "-1");
    themes.focus();
    fireEvent.keyDown(tabs, { key: "ArrowRight" });
    expect(within(tabs).getByRole("tab", { name: "Interior" })).toHaveAttribute("aria-selected", "true");
    expect(document.activeElement).toBe(within(tabs).getByRole("tab", { name: "Interior" }));
    // the scope chosen on Interior is the scope on Themes
    const scope = () => screen.getByRole("radiogroup", { name: "Apply to" });
    fireEvent.click(within(scope()).getByRole("radio", { name: /^Floor: Ground floor/ }));
    fireEvent.keyDown(tabs, { key: "ArrowLeft" });
    expect(within(tabs).getByRole("tab", { name: "Themes" })).toHaveAttribute("aria-selected", "true");
    expect(within(scope()).getByRole("radio", { name: /^Floor: Ground floor/ })).toHaveAttribute("aria-checked", "true");
    // no room is selected: the room scope says how to get one
    expect(within(scope()).getByRole("radio", { name: /^Room/ })).toBeDisabled();
    // Selected has no scope bar; End and Home reach the ends
    fireEvent.keyDown(tabs, { key: "End" });
    expect(within(tabs).getByRole("tab", { name: "Selected" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("radiogroup", { name: "Apply to" })).not.toBeInTheDocument();
    fireEvent.keyDown(tabs, { key: "Home" });
    expect(within(tabs).getByRole("tab", { name: "Themes" })).toHaveAttribute("aria-selected", "true");
  });
});


describe("the Interior and Exterior groups", () => {
  it("put every finish slot of each side in exactly one group, and nothing that is not a slot", async () => {
    const { SLOTS } = await import("../features/viewer3d/design/catalog");
    const { EXTERIOR_GROUPS, INTERIOR_GROUPS } = await import("../features/viewer3d/workspace/FinishesTab");
    for (const [area, groups] of [["interior", INTERIOR_GROUPS], ["exterior", EXTERIOR_GROUPS]] as const) {
      const grouped = groups.flatMap((g) => g.slots);
      expect(new Set(grouped).size, `${area}: a slot in two groups`).toBe(grouped.length);
      expect([...grouped].sort()).toEqual(SLOTS.filter((s) => s.area === area).map((s) => s.id).sort());
    }
  });

  it("previews a finish from a group, and keeps it on Apply", async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    fireEvent.click(screen.getByRole("tab", { name: "Interior" }));
    // Walls is open; Kitchen opens on a click, and both stay open
    expect(screen.getByRole("button", { name: /Interior walls/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Kitchen/ }));
    expect(screen.getByRole("button", { name: /Kitchen countertops/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Interior walls/ })).toBeInTheDocument();
    // search narrows to matching finishes
    fireEvent.change(screen.getByRole("searchbox", { name: "Search interior finishes" }), { target: { value: "counter" } });
    expect(screen.queryByRole("button", { name: /Interior walls/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Kitchen countertops/ }));
    const picker = screen.getByRole("group", { name: "Finishes for Kitchen countertops" });
    const choice = within(picker).getAllByRole("button", { pressed: false })[0];
    fireEvent.click(choice);
    expect(screen.getByText(/Previewing/)).toHaveTextContent(/for kitchen countertops on the whole building/);
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(screen.getByRole("button", { name: "Undo" })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Kitchen countertops/ })).toHaveTextContent("Set here");
  });
});
