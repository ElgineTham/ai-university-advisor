// specs/planner-major-rules.md, AC-25: overlap notes under a plan on the Plan tab.
import { describe, expect, it } from "vitest";
import { CS_AREAS, INFEASIBLE, PLAN_A, feasible } from "./fixtures";
import { built, norm, okJson, screen, setupApp, ui, within } from "./helpers";
import { planToCsv as toCsv } from "../src/csv";

// The names come from the major's `areas` (specs/major-choice.md, section 5).
const planToCsv = (p: any) => toCsv(p, CS_AREAS);

const completedText = (x: string, y: string) =>
  `${x} and ${y} overlap. UW doesn't give full credit for both, so we counted only one.`;
const plannedText = (x: string, y: string) =>
  `${x} overlaps with ${y}. UW doesn't give full credit for both, so check with an adviser whether you need both.`;

const pair = (course: string, other: string) => ({ course, with: other });

// PLAN_A's quarters hold CSE 121, MATH 124 and CSE 311.
// The innermost elements that speak of an overlap: one per note.
const overlapNotes = () => {
  const all = Array.from(ui.results().querySelectorAll("*")).filter((e) =>
    /overlap/i.test(e.textContent ?? ""),
  );
  return all.filter((e) => !all.some((o) => o !== e && e.contains(o)));
};
const texts = () => overlapNotes().map((p) => p.textContent);

async function show(plan: unknown) {
  const { user } = await setupApp({ plan: () => okJson(feasible(plan)) });
  await built(user);
}

describe("AC-25 overlap notes", () => {
  it("AC-25 both completed: X is not in the plan's quarters", async () => {
    await show({ ...PLAN_A, overlaps: [pair("MATH 126", "MATH 136")] });
    expect(texts()).toEqual([completedText("MATH 126", "MATH 136")]);
  });

  it("AC-25 X is planned: check with an adviser", async () => {
    await show({ ...PLAN_A, overlaps: [pair("CSE 311", "MATH 136")] });
    expect(texts()).toEqual([plannedText("CSE 311", "MATH 136")]);
  });

  it("AC-25 only X decides the wording, not the other course", async () => {
    await show({ ...PLAN_A, overlaps: [pair("CSE 142", "CSE 121")] });
    expect(texts()).toEqual([completedText("CSE 142", "CSE 121")]);
  });

  it("AC-25 several notes, one each, in order, outside the table", async () => {
    await show({
      ...PLAN_A,
      overlaps: [
        pair("MATH 124", "MATH 134"),
        pair("PHYS 121", "PHYS 141"),
        pair("CSE 121", "CSE 142"),
      ],
    });
    expect(texts()).toEqual([
      plannedText("MATH 124", "MATH 134"),
      completedText("PHYS 121", "PHYS 141"),
      plannedText("CSE 121", "CSE 142"),
    ]);
    const table = within(ui.results()).getByRole("table");
    for (const p of overlapNotes()) {
      // redesign, section 9: in "Before you rely on this plan", not in the closed group
      expect(table.contains(p)).toBe(false);
      expect(p.closest("details:not([open])")).toBeNull();
    }
  });

  it("AC-25 keeps the ignored-courses note", async () => {
    await show({
      ...PLAN_A,
      ignored_completed: ["ENGL 131"],
      overlaps: [pair("CSE 311", "MATH 136")],
    });
    expect(norm(ui.results())).toContain("Not in our course list, ignored: ENGL 131");
    expect(overlapNotes()).toHaveLength(1);
  });

  it.each([
    ["missing", PLAN_A],
    ["empty", { ...PLAN_A, overlaps: [] }],
  ])("AC-25 nothing when the field is %s", async (_name, plan) => {
    await show(plan);
    expect(screen.getByRole("heading", { level: 2, name: "Your plan" })).toBeInTheDocument();
    expect(norm(ui.results())).not.toMatch(/overlap/i);
  });

  it("AC-25 nothing for a plan that does not fit", async () => {
    const { user } = await setupApp({ plan: () => okJson(INFEASIBLE) });
    await user.click(ui.build());
    await screen.findByText(/CSE 421/);
    expect(norm(ui.results())).not.toMatch(/overlap/i);
  });

  it("AC-25 the CSV does not change", () => {
    const withOverlaps = { ...PLAN_A, overlaps: [pair("CSE 311", "MATH 136")] };
    expect(planToCsv(withOverlaps as never)).toBe(planToCsv(PLAN_A as never));
  });
});
