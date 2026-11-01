import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VastuPanel } from "../components/validation/Panels";
import type { VastuReport } from "../lib/types";

const report: VastuReport = {
  enabled: true, profile_id: "vastu-common", profile_version: "1.2.0", strength: "high", score: 61,
  disclaimer: "Vastu is a preference.",
  conflicts: ["The master bedroom and the staircase both prefer the south-west; the staircase has it."],
  outcomes: [{
    rule_id: "V-MASTER", title: "Master Bedroom", room_ids: ["M"], level: 0, outcome: "not_met",
    preferred_zones: ["SW"], acceptable_zones: ["S", "W"], actual_zone: "NE", weight: 3, explanation: "",
    why_not: "Why not the south-west: the staircase is there, and Vastu wants it there too, so the two compete for that corner.",
  }],
};

describe("VastuPanel", () => {
  it("says why a key room missed its zone and lists competing corners", () => {
    render(<VastuPanel report={report} />);
    expect(screen.getByText("Competing corners")).toBeInTheDocument();
    expect(screen.getByText(/both prefer the south-west/)).toBeInTheDocument();
    expect(screen.getByText(/Why not the south-west: the staircase is there/)).toBeInTheDocument();
  });

  it("shows no conflict box when nothing competes", () => {
    render(<VastuPanel report={{ ...report, conflicts: [] }} />);
    expect(screen.queryByText("Competing corners")).not.toBeInTheDocument();
  });
});
