// Geometry edits from the 3D workspace on a saved plan: sent to the server as typed commands, a refusal explained
// with the server's reasons (the plan stays as it was), an accepted edit a new plan version, and undo a restore of
// the version before it.

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import demo from "../fixtures/demo.json";
import { ToastProvider } from "../components/ui";
import { Plan3DPage } from "../features/editor/Plan3DPage";
import { emptyDesign } from "../features/viewer3d/design/document";
import { api, ApiError } from "../lib/api";
import type { PlanResponse } from "../lib/types";

const response = (version: number): PlanResponse => ({
  plan_id: "p1", version, project_id: null, versions: [], candidate: demo.candidate, summary: demo.summary,
}) as unknown as PlanResponse;

afterEach(() => vi.restoreAllMocks());

describe("moving a room from the 3D workspace", () => {
  it("explains a refusal, makes a new version when allowed, and undoes it by restoring the version before", { timeout: 40000 }, async () => {
    vi.spyOn(api, "plan").mockResolvedValue(response(3));
    vi.spyOn(api, "design").mockResolvedValue({ design: emptyDesign(), design_version: 1 } as never);
    const edit = vi.spyOn(api, "edit")
      .mockRejectedValueOnce(new ApiError("EDIT_REJECTED", "The edit breaks a hard constraint and was not applied.", 422, [
        { code: "MULTI_FLOOR_ALIGNMENT_FAILED", message: "Staircase on level(s) [1] does not align with the ground floor stair." },
      ]))
      .mockResolvedValueOnce(response(4));
    const restore = vi.spyOn(api, "restore").mockResolvedValue(response(5));

    render(
      <ToastProvider>
        <MemoryRouter initialEntries={["/plans/p1/3d"]}>
          <Routes><Route path="/plans/:planId/3d" element={<Plan3DPage />} /></Routes>
        </MemoryRouter>
      </ToastProvider>,
    );
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    fireEvent.click(screen.getByRole("tab", { name: /Selected/ }));
    fireEvent.click(screen.getAllByRole("button", { name: /^Living Room/ })[0]);
    fireEvent.click(await screen.findByRole("button", { name: "Living Room · floor" }));

    // refused: the reason is the server's, the plan is unchanged and there is nothing to undo
    fireEvent.click(await screen.findByRole("button", { name: "Move the room north" }));
    expect(await screen.findByText(/does not align with the ground floor stair/)).toBeInTheDocument();
    expect(edit).toHaveBeenNthCalledWith(1, "p1", 3, expect.objectContaining({ type: "move_room", room_id: expect.any(String), dy_mm: expect.any(Number) }), true);
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();

    // allowed: a new version, which undo takes back by restoring version 3
    fireEvent.click(screen.getByRole("button", { name: "Move the room north" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Undo" })).not.toBeDisabled());
    expect(edit).toHaveBeenNthCalledWith(2, "p1", 3, expect.objectContaining({ type: "move_room" }), true);
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(restore).toHaveBeenCalledWith("p1", 3, 4));
    await waitFor(() => expect(screen.getByRole("button", { name: "Redo" })).not.toBeDisabled());
  });
});
