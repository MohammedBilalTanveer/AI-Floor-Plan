import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Field } from "../components/ui";
import { HelpProvider, InfoButton } from "../components/help/Help";
import { HELP_GROUPS, HELP_TOPICS } from "../features/requirements/helpContent";

function renderWithHelp() {
  return render(
    <HelpProvider topics={HELP_TOPICS} groups={HELP_GROUPS}>
      <Field label="Units" info="units"><input aria-label="units input" /></Field>
      <InfoButton topic="does-not-exist" />
    </HelpProvider>,
  );
}

describe("help content", () => {
  it("has a topic for every id the index and related links point to", () => {
    const ids = new Set(Object.keys(HELP_TOPICS));
    for (const g of HELP_GROUPS) for (const id of g.topics) expect(ids, `group ${g.title} → ${id}`).toContain(id);
    for (const topic of Object.values(HELP_TOPICS)) {
      expect(topic.summary.length).toBeGreaterThan(10);
      expect(topic.why.length).toBeGreaterThan(10);
      for (const id of topic.related ?? []) expect(ids, `${topic.id} → ${id}`).toContain(id);
    }
  });

  it("explains every topic shown in the index", () => {
    const listed = new Set(HELP_GROUPS.flatMap((g) => g.topics));
    expect(Object.keys(HELP_TOPICS).filter((id) => !listed.has(id))).toEqual([]);
  });
});

describe("help panel", () => {
  it("opens from the i button with the explanation, and closes with Escape", () => {
    renderWithHelp();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Explain: Feet or metres?" }));
    const panel = screen.getByRole("dialog", { name: "Feet or metres?" });
    expect(within(panel).getByText("Why this exists")).toBeInTheDocument();
    expect(within(panel).getByText("0.3048 m (about 30 cm)")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("follows related topics, goes back, and lists all topics", () => {
    renderWithHelp();
    fireEvent.click(screen.getByRole("button", { name: "Explain: Feet or metres?" }));
    fireEvent.click(screen.getByRole("button", { name: "Frontage and depth" }));
    expect(screen.getByRole("dialog", { name: "Frontage and depth" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByRole("dialog", { name: "Feet or metres?" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /All help topics/ }));
    expect(screen.getByRole("dialog", { name: "Help topics" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Setbacks/ })).toBeInTheDocument();
  });

  it("hides i buttons for unknown topics", () => {
    renderWithHelp();
    expect(screen.getAllByRole("button", { name: /^Explain:/ })).toHaveLength(1);
  });
});
