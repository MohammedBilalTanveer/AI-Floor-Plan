import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import demo from "../fixtures/demo.json";
import { ToastProvider } from "../components/ui";
import { Plan3DPage } from "../features/editor/Plan3DPage";
import { WorkspacePage } from "../features/editor/WorkspacePage";
import Live3DView from "../features/viewer3d/Live3DView";
import { framing, visibleStoreys } from "../features/viewer3d/Scene";
import { buildModel } from "../features/viewer3d/build";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;

describe("3D live view", () => {
  it("says plainly when WebGL is not available, and leaves the 2D plan alone", () => {
    // jsdom has no WebGL, like a browser with hardware acceleration switched off
    render(<Live3DView plan={plan} revision={1} level={0} selectedRoom={null} onSelectRoom={() => {}} unit="ft" title="Demo" />);
    expect(screen.getByText("3D needs WebGL")).toBeInTheDocument();
    expect(screen.getByText(/The 2D plan, checks and\s+exports all work/)).toBeInTheDocument();
  });

  it("lives on a page of its own, reached from the 2D page with the same version, floor and room", async () => {
    render(<ToastProvider><MemoryRouter><WorkspacePage demoMode /></MemoryRouter></ToastProvider>);
    // the 2D page stays a 2D page: no 3D switch, no 3D canvas, one button to the 3D page
    expect(screen.queryByRole("radiogroup", { name: "Plan view" })).not.toBeInTheDocument();
    expect(screen.queryByText("3D needs WebGL")).not.toBeInTheDocument();
    const to3d = screen.getByRole("link", { name: /View in 3D/ });
    expect(to3d).toHaveAttribute("href", "/demo/3d?version=1");
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Floor" })).getByRole("radio", { name: "Floor 1" }));
    const room = plan.floors[1].rooms[0];
    fireEvent.click(screen.getAllByRole("button", { name: new RegExp(room.name) })[0]);
    expect(to3d).toHaveAttribute("href", `/demo/3d?version=1&level=1&room=${room.id}`);

    render(
      <MemoryRouter initialEntries={[`/demo/3d?version=1&level=1&room=${room.id}`]}>
        <Routes><Route path="/demo/3d" element={<Plan3DPage demoMode />} /></Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText("3D needs WebGL")).toBeInTheDocument();
    expect(screen.getByText(new RegExp(`version 1 · ${room.name}`))).toBeInTheDocument();
    const back = screen.getByRole("link", { name: "2D plan" });
    expect(back).toHaveAttribute("href", `/demo?version=1&level=1&room=${room.id}`);
  });
});

describe("view modes", () => {
  const model = buildModel(plan);

  it("hides the floors above the one in focus when looking into it", () => {
    expect([...visibleStoreys(model, "exterior", 0)]).toEqual([0, 1]);
    expect([...visibleStoreys(model, "cutaway", 0)]).toEqual([0]);
    expect([...visibleStoreys(model, "top", 1)]).toEqual([0, 1]);
  });

  it("opens up the character's floor (seen from above at an angle) as the cutaway does, and the Top view's", async () => {
    const { cutsOpen, cutHeight } = await import("../features/viewer3d/navigation");
    expect((["exterior", "top", "interior", "cutaway", "walk", "character"] as const).filter(cutsOpen)).toEqual(["top", "cutaway", "character"]);
    // the walker sees from eye level: nothing above is taken away
    expect([...visibleStoreys(model, "walk", 0)]).toEqual([0, 1]);
    expect([...visibleStoreys(model, "character", 0)]).toEqual([0]);
    expect(cutHeight("character")).toBeLessThan(1.5);
  });

  it("keeps the Top view on the floor in focus and over the plot when panned", async () => {
    const THREE = await import("three");
    const { clampTopTarget, TOP } = await import("../features/viewer3d/CameraRigs");
    const fp = [0, 0, 10, 12] as const;
    const far = clampTopTarget(new THREE.Vector3(80, 9, -50), fp, 3.2);
    expect([far.x, far.y, far.z]).toEqual([14, 3.2, -4]);
    const inside = clampTopTarget(new THREE.Vector3(5, 0, 6), fp, 3.2);
    expect([inside.x, inside.y, inside.z]).toEqual([5, 3.2, 6]);
    // tilted, it still looks down on the floor: never round towards side-on
    expect(TOP.maxTilt).toBeLessThanOrEqual((70 * Math.PI) / 180);
    expect(TOP.tilted).toBeLessThanOrEqual(TOP.maxTilt);
  });

  it("frames the building from the road, and a room from inside it", () => {
    const outside = framing(model, plan, "exterior", 0, null);
    expect(outside.position.x).toBeGreaterThan(outside.target.x); // the demo's road is to the east (+X)
    expect(outside.position.y).toBeGreaterThan(model.bounds.max[1]);
    const living = plan.floors[0].rooms.find((r) => r.type === "living")!;
    const inside = framing(model, plan, "interior", 0, living.id);
    const info = model.rooms.find((r) => r.id === living.id)!;
    expect(inside.position.x).toBeGreaterThan(info.area[0]);
    expect(inside.position.x).toBeLessThan(info.area[2]);
    expect(inside.position.y).toBeCloseTo(1.55, 6);
  });
});
