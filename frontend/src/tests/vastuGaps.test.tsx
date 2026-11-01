import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VastuGaps } from "../components/validation/VastuGaps";

describe("VastuGaps", () => {
  it("states each placement not met and partly met", () => {
    render(<VastuGaps gaps={[
      { outcome: "not_met", title: "Kitchen", text: "Kitchen is mostly in the north (preferred: south-east)" },
      { outcome: "partly_met", title: "Master Bedroom", text: "Master Bedroom: only 40% of it is in the south-west" },
    ]} />);
    expect(screen.getByText("Vastu not met (1)")).toBeInTheDocument();
    expect(screen.getByText(/Kitchen is mostly in the north/)).toBeInTheDocument();
    expect(screen.getByText("Vastu partly met (1)")).toBeInTheDocument();
  });

  it("says so when everything is met", () => {
    render(<VastuGaps gaps={[]} />);
    expect(screen.getByText(/every placement checked is met/)).toBeInTheDocument();
  });

  it("shortens long lists on a card", () => {
    const gaps = Array.from({ length: 5 }, (_, i) => ({ outcome: "not_met" as const, title: `R${i}`, text: `Room ${i} out of zone` }));
    render(<VastuGaps gaps={gaps} limit={3} />);
    expect(screen.getByText("and 2 more (Vastu tab)")).toBeInTheDocument();
  });
});
