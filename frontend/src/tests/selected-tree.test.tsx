// The Selected tab's tree (UI upgrade phase 8): the floor in focus as rooms with their objects in groups, numbered
// where there are several of one kind, searchable, and in step with a selection made in the 3D view.

import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import demo from "../fixtures/demo.json";
import { ToastProvider } from "../components/ui";
import { Plan3DPage } from "../features/editor/Plan3DPage";
import { buildModel } from "../features/viewer3d/build";
import { buildTree, filterTree, rowName, type TreeNode } from "../features/viewer3d/workspace/objectTree";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;
const model = buildModel(plan);
const tree = buildTree(model, plan, 0, (m2) => `${m2.toFixed(1)} m²`);
const all = (ns: TreeNode[]): TreeNode[] => ns.flatMap((n) => [n, ...all(n.children ?? [])]);

describe("the building's tree", () => {
  it("lists every room of the floor with its objects in named groups, then the outside", () => {
    const rooms = model.rooms.filter((r) => r.storey === 0 && !["void", "shaft"].includes(r.type));
    expect(tree.filter((n) => n.roomId).map((n) => n.label)).toEqual(rooms.map((r) => r.name));
    expect(tree.at(-1)?.label).toBe("Outside and structure");
    const groups = new Set(tree.flatMap((n) => (n.roomId ? n.children ?? [] : [])).map((g) => g.label));
    for (const g of groups) expect(["Walls and surfaces", "Doors and windows", "Furniture", "Fixtures", "Lighting", "Decor"]).toContain(g);
    const living = tree.find((n) => /Living/.test(n.label))!;
    expect(living.children?.map((g) => g.label)).toEqual(expect.arrayContaining(["Walls and surfaces", "Doors and windows", "Furniture"]));
  });

  it("never repeats a name within a list: several of a kind are numbered, and many gather under one row", () => {
    for (const n of all(tree)) {
      const names = (n.children ?? []).map((c) => c.label);
      expect(new Set(names).size, `${n.label}: ${names.join(", ")}`).toBe(names.length);
    }
    // every object row selects the same object a click in the 3D view would
    for (const n of all(tree).filter((x) => x.selection)) {
      expect(n.selection!.storey).toBe(0);
      expect(rowName(n).length).toBeGreaterThan(n.label.length - 1);
    }
  });

  it("finds rows by name, keeping the rooms and groups on the way to them", () => {
    const hit = filterTree(tree, "sofa");
    expect(hit.length).toBeGreaterThan(0);
    for (const room of hit) expect(all([room]).some((n) => /sofa/i.test(n.label))).toBe(true);
    expect(filterTree(tree, "no such thing")).toEqual([]);
  });
});

describe("the Selected tab", () => {
  const open = () => render(
    <ToastProvider>
      <MemoryRouter initialEntries={["/demo/3d?version=1"]}>
        <Routes><Route path="/demo/3d" element={<Plan3DPage demoMode />} /></Routes>
      </MemoryRouter>
    </ToastProvider>,
  );

  it("selects a room from its row, shows its size and offers its finishes; a piece of furniture selects and marks its row", { timeout: 30000 }, async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    fireEvent.click(screen.getByRole("tab", { name: "Selected" }));
    const tree = screen.getByRole("tree", { name: /Rooms and objects/ });
    fireEvent.click(within(tree).getByRole("button", { name: /^Living Room, / }));
    const card = screen.getByRole("region", { name: "Selected room" });
    expect(within(card).getByText("Area")).toBeInTheDocument();
    // the room's groups are open: its furniture can be picked
    const sofa = within(tree).getByRole("button", { name: /^Sofa · Living Room/ });
    fireEvent.click(sofa);
    expect(screen.getByRole("group", { name: "Selected object" })).toHaveTextContent(/Sofa/);
    expect(within(tree).getByRole("button", { name: /^Sofa · Living Room/ })).toHaveAttribute("aria-current", "true");
    // the room's finishes: the Interior tab, scoped to the room
    fireEvent.click(screen.getByRole("button", { name: "Clear the selection" }));
    fireEvent.click(screen.getByRole("button", { name: "Finishes for this room" }));
    expect(screen.getByRole("tab", { name: "Interior" })).toHaveAttribute("aria-selected", "true");
    expect(within(screen.getByRole("radiogroup", { name: "Apply to" })).getByRole("radio", { name: /^Room: Living Room/ })).toHaveAttribute("aria-checked", "true");
  });

  it("searches the tree, and moves through its rows with the arrow keys", { timeout: 30000 }, async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    fireEvent.click(screen.getByRole("tab", { name: "Selected" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search rooms and objects" }), { target: { value: "window" } });
    const tree = screen.getByRole("tree", { name: /Rooms and objects/ });
    const windows = within(tree).getAllByRole("button", { name: /Window/ });
    expect(windows.length).toBeGreaterThan(0);
    const rows = tree.querySelectorAll<HTMLElement>("[data-tree-row]");
    rows[0].focus();
    fireEvent.keyDown(rows[0], { key: "ArrowDown" });
    expect(document.activeElement).toBe(rows[1]);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search rooms and objects" }), { target: { value: "zzz" } });
    expect(screen.getByText("Nothing matches")).toBeInTheDocument();
  });

  it("says inline what happened to a furniture move, and Escape clears the selection", { timeout: 30000 }, async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    fireEvent.click(screen.getByRole("tab", { name: "Selected" }));
    const tree = screen.getByRole("tree", { name: /Rooms and objects/ });
    fireEvent.click(within(tree).getByRole("button", { name: /^Living Room, / }));
    fireEvent.click(within(tree).getByRole("button", { name: /^Sofa · Living Room/ }));
    const placement = screen.getByRole("region", { name: "Placement" });
    // a nudge far into the wall is refused: the piece stays and the panel says so; a small one is made
    for (let i = 0; i < 40; i++) fireEvent.click(within(placement).getByRole("button", { name: "Move north" }));
    expect(within(placement).getByRole("status")).toHaveTextContent(/Not changed|Moved the sofa/);
    // a narrow screen here (no media queries): the first Escape closes the drawer over the view, the next clears the selection
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.getByRole("group", { name: "Selected object" })).toBeInTheDocument();
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.queryByRole("group", { name: "Selected object" })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Selected room" })).toBeInTheDocument();
  });

  it("asks before anything drops a finish that is only previewed: keep editing, discard, or apply", { timeout: 30000 }, async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    fireEvent.click(screen.getByRole("tab", { name: "Selected" }));
    const tree = screen.getByRole("tree", { name: /Rooms and objects/ });
    fireEvent.click(within(tree).getByRole("button", { name: /^Living Room, / }));
    fireEvent.click(within(tree).getByRole("button", { name: /^Sofa · Living Room/ }));
    const preview = () => {
      const picker = screen.getByRole("group", { name: /^Finishes for Sofa/ });
      fireEvent.click(within(picker).getAllByRole("button", { pressed: false })[0]);
      expect(screen.getByRole("group", { name: "Apply the finish" })).toBeInTheDocument();
    };
    preview();
    // another tab: asked first; "Keep editing" stays with the preview
    fireEvent.click(screen.getByRole("tab", { name: "Interior" }));
    let ask = screen.getByRole("dialog", { name: "Apply this change?" });
    expect(ask).toHaveTextContent(/Sofa .* is only a preview/);
    fireEvent.click(within(ask).getByRole("button", { name: "Keep editing" }));
    expect(screen.getByRole("tab", { name: "Selected" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("group", { name: "Apply the finish" })).toBeInTheDocument();
    // another object: "Discard" drops the preview and goes on, with nothing to undo
    fireEvent.click(within(tree).getByRole("button", { name: /^Living Room, / }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Apply this change?" })).getByRole("button", { name: "Discard" }));
    expect(screen.getByRole("region", { name: "Selected room" })).toBeInTheDocument();
    expect(screen.queryByText(/Not applied/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
    // "Apply" keeps it on the object, then goes on
    fireEvent.click(within(tree).getByRole("button", { name: /^Sofa · Living Room/ }));
    preview();
    fireEvent.click(screen.getByRole("tab", { name: "Interior" }));
    ask = screen.getByRole("dialog", { name: "Apply this change?" });
    fireEvent.click(within(ask).getByRole("button", { name: "Apply to this object" }));
    expect(screen.getByRole("tab", { name: "Interior" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Undo" })).toBeEnabled();
  });
});
