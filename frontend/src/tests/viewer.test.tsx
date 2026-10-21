import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import demo from "../fixtures/demo.json";
import { PlanViewer } from "../components/floor-plan/PlanViewer";
import { ToastProvider } from "../components/ui";
import { WorkspacePage } from "../features/editor/WorkspacePage";

const svg = (demo.svgs as Record<string, string>)["0"];

describe("PlanViewer", () => {
  it("renders the canonical fixture SVG with selectable rooms", () => {
    const { container } = render(<PlanViewer svg={svg} />);
    const rooms = container.querySelectorAll("[data-room-id]");
    expect(rooms.length).toBe(demo.candidate.plan.floors[0].rooms.length);
  });

  it("selects a room on click and highlights it", () => {
    const onSelect = vi.fn();
    const { container, rerender } = render(<PlanViewer svg={svg} onSelect={onSelect} />);
    const room = container.querySelector("[data-room-id]")!;
    const host = container.querySelector(".plan-viewer")!;
    fireEvent.pointerDown(room, { clientX: 10, clientY: 10, pointerId: 1 });
    fireEvent.pointerUp(host, { clientX: 10, clientY: 10, pointerId: 1 });
    const id = room.getAttribute("data-room-id");
    expect(onSelect).toHaveBeenCalledWith(id);
    rerender(<PlanViewer svg={svg} onSelect={onSelect} selectedId={id} />);
    expect(room.classList.contains("is-selected")).toBe(true);
  });

  it("hides layers through CSS classes, never by mutating geometry", () => {
    const { container } = render(<PlanViewer svg={svg} hiddenLayers={["DIMENSION"]} />);
    expect(container.querySelector(".plan-viewer")!.className).toContain("hide-DIMENSION");
    expect(container.querySelector('[data-layer="DIMENSION"]')).not.toBeNull();
  });
});

describe("Workspace demo mode", () => {
  it("works from the local fixture without the backend", () => {
    render(
      <ToastProvider>
        <MemoryRouter><WorkspacePage demoMode /></MemoryRouter>
      </ToastProvider>,
    );
    expect(screen.getAllByText("Demo fixture").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /export/i })).toBeDisabled();
    fireEvent.click(screen.getAllByRole("button", { name: /Master Bedroom/ })[0]);
    expect(screen.getByLabelText("Room name")).toHaveValue("Master Bedroom");
  });
});
