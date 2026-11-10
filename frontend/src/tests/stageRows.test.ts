import { describe, expect, it } from "vitest";
import { stageRows } from "../features/generation/GenerationStatusPage";

const states = (rows: ReturnType<typeof stageRows>) => rows.map((r) => `${r.name}:${r.state}`);

describe("generation stage rows", () => {
  it("spins on the stage that is running", () => {
    const rows = stageRows([
      { name: "validating_requirements", status: "done", seconds: 0.1 },
      { name: "generating_candidates", status: "running", info: { floor: 1 } },
    ], false);
    expect(states(rows)).toEqual([
      "validating_requirements:done", "generating_candidates:running", "validating_candidates:todo", "scoring:todo", "rendering:todo",
    ]);
  });

  it("follows a retry back to generating and reopens the stages after it", () => {
    const rows = stageRows([
      { name: "validating_requirements", status: "done", seconds: 0 },
      { name: "generating_candidates", status: "done", seconds: 8 },
      { name: "validating_candidates", status: "done", seconds: 0 },
      { name: "scoring", status: "done", seconds: 0 },
      { name: "generating_candidates", status: "running", info: { retry: "rectangular house" } },
    ], false);
    expect(states(rows)).toEqual([
      "validating_requirements:done", "generating_candidates:running", "validating_candidates:todo", "scoring:todo", "rendering:todo",
    ]);
    expect(rows[1].info).toEqual({ retry: "rectangular house" });
  });

  it("shows the next stage as in progress when nothing is marked running yet", () => {
    const rows = stageRows([
      { name: "validating_requirements", status: "done", seconds: 0 },
      { name: "generating_candidates", status: "done", seconds: 8 },
      { name: "validating_candidates", status: "done", seconds: 0 },
      { name: "scoring", status: "done", seconds: 0 },
    ], false);
    expect(rows[4].state).toBe("running");
  });

  it("adds up the time of every pass once the job is finished", () => {
    const rows = stageRows([
      { name: "validating_requirements", status: "done", seconds: 0 },
      { name: "generating_candidates", status: "done", seconds: 8 },
      { name: "validating_candidates", status: "done", seconds: 0.5 },
      { name: "scoring", status: "done", seconds: 0 },
      { name: "generating_candidates", status: "done", seconds: 4 },
      { name: "validating_candidates", status: "done", seconds: 0.5 },
      { name: "scoring", status: "done", seconds: 0 },
      { name: "rendering", status: "done", seconds: 0.2, info: { candidates: 3 } },
    ], true);
    expect(rows.every((r) => r.state === "done")).toBe(true);
    expect(rows[1].seconds).toBe(12);
    expect(rows[2].seconds).toBe(1);
    expect(rows[4].info).toEqual({ candidates: 3 });
  });
});
