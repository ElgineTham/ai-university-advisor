// specs/starting-course.md, section 6: AC-16, AC-17, AC-24.
import { describe, expect, it } from "vitest";
import { BASE, DETAILS_311, INFEASIBLE, PLAN_A, PROGRAMMING, feasible } from "./fixtures";
import {
  built,
  groupButton,
  norm,
  occurrences,
  okJson,
  openDetails,
  posted,
  selectIn,
  screen,
  setNum,
  setupApp,
  ui,
  within,
} from "./helpers";

const QUESTION = PROGRAMMING.question;
const OPTIONS = [
  "CSE 121: New to programming",
  "CSE 122: Some experience",
  "CSE 123: A lot of experience",
];
const select = async () => selectIn(QUESTION)!; // redesign, section 5: in "Where you start"
const follows = (a: Element, b: Element) =>
  Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

const LANG = {
  id: "lang",
  question: "Where are you starting in language?",
  default: "JPN 102",
  options: [
    { course: "JPN 101", label: "None" },
    { course: "JPN 102", label: "A year" },
  ],
};

// redesign, section 8: a first "doesn't fit" is solved by itself, so nothing may fit here
// The first request and the search from 16 to 20 fail, so that the fix buttons appear.
const infeasibleThenOk = (_body: unknown, i: number) =>
  okJson(i < 6 ? INFEASIBLE : feasible(PLAN_A));

describe("AC-16 starting course select", () => {
  it("AC-16 shows the question, the three options in order and the default chosen", async () => {
    const { api } = await setupApp();
    const el = await select();
    expect(el.tagName).toBe("SELECT");
    const options = within(el).getAllByRole("option") as HTMLOptionElement[];
    expect(options.map((o) => norm(o))).toEqual(OPTIONS);
    expect(el).toHaveValue("CSE 121");
    expect(options[0].selected).toBe(true);
    expect(api.urls().filter((u) => u === `${BASE}/majors`)).toHaveLength(1);
  });

  // Redesign, section 5: the select is in the group "Where you start", after "When".
  it("AC-16 is inside the form, after Graduate by, with the help text", async () => {
    await setupApp();
    const el = await select();
    const form = screen.getByRole("form", { name: "Plan settings" });
    expect(form).toContainElement(el);
    expect(follows(groupButton("When")!, groupButton("Where you start")!)).toBe(true);
    expect(follows(groupButton("Where you start")!, el)).toBe(true);
    expect(follows(el, ui.build())).toBe(true);
    expect(norm(form)).toContain("Courses you've already taken are skipped.");
  });

  it("AC-16 the selected default comes from the response, not the first option", async () => {
    const { api, user } = await setupApp({
      startingPoints: [{ ...PROGRAMMING, default: "CSE 122" }],
    });
    expect(await select()).toHaveValue("CSE 122");
    await built(user);
    expect(api.bodies()[0].starting_points).toEqual({ programming: "CSE 122" });
  });

  it("AC-16 submits the default", async () => {
    const { api, user } = await setupApp();
    await select();
    await built(user);
    expect(api.bodies()[0].starting_points).toEqual({ programming: "CSE 121" });
  });

  it("AC-16 submits the chosen course", async () => {
    const { api, user } = await setupApp();
    await user.selectOptions(await select(), "CSE 123");
    await built(user);
    expect(api.bodies()[0].starting_points).toEqual({ programming: "CSE 123" });
  });

  // Redesign, section 8: the raise button is gone; the slider and the search take its place.
  it.each(["Graduate one quarter later", "the slider"])(
    "AC-16 %s keeps the chosen course",
    async (how) => {
      const { api, user } = await setupApp({ plan: infeasibleThenOk });
      await user.selectOptions(await select(), "CSE 123");
      await user.click(ui.build());
      await screen.findByText("It doesn't fit with 20 credits per quarter either.");
      if (how === "the slider") setNum(ui.maxCredits(), 18);
      else await user.click(screen.getByRole("button", { name: how }));
      await posted(api, 7);
      for (const body of api.bodies()) {
        expect(body.starting_points).toEqual({ programming: "CSE 123" });
      }
      expect(await select()).toHaveValue("CSE 123");
    },
  );

  it("AC-16 shows one select per starting point and sends every selection", async () => {
    const { api, user } = await setupApp({ startingPoints: [PROGRAMMING, LANG] });
    const first = await select();
    const second = screen.getByRole("combobox", { name: LANG.question });
    expect(follows(first, second)).toBe(true);
    expect(second).toHaveValue("JPN 102");
    await user.selectOptions(first, "CSE 122");
    await built(user);
    expect(api.bodies()[0].starting_points).toEqual({ programming: "CSE 122", lang: "JPN 102" });
  });
});

describe("AC-24 no starting points", () => {
  it(
    "AC-24 a major without starting points: no select, no field, planning still works",
    async () => {
      const { api, user } = await setupApp({ startingPoints: [] });
      expect(api.urls()).toContain(`${BASE}/majors`);
      expect(screen.queryByRole("combobox", { name: QUESTION })).toBeNull();
      const selects = screen.getByRole("form", { name: "Plan settings" }).querySelectorAll("select");
      expect(selects).toHaveLength(4); // start and graduate-by quarter and year only
      expect(document.body.textContent).not.toContain("already taken are skipped");
      await built(user);
      expect(api.bodies()[0]).toEqual({
        start: "AU2026",
        graduate_by: "SP2030",
        completed: [],
        max_credits: 15,
        include_summer: false,
        major: "cs",
      });
      expect(screen.getByRole("table")).toBeInTheDocument();
    },
  );

  it("AC-24 fix buttons still omit the field", async () => {
    const { api, user } = await setupApp({ startingPoints: [], plan: infeasibleThenOk });
    await user.click(ui.build());
    await screen.findByText("It doesn't fit with 20 credits per quarter either."); // redesign, section 8
    await user.click(screen.getByRole("button", { name: "Graduate one quarter later" }));
    await posted(api, 7);
    for (const body of api.bodies()) expect("starting_points" in body).toBe(false);
  });
});

describe("AC-17 recommended courses in the dialog", () => {
  async function dialogText(recommended: string[][]) {
    const { user } = await setupApp({ details: () => okJson({ ...DETAILS_311, recommended }) });
    await openDetails(user);
    const dialog = await screen.findByRole("region", { name: "CSE 311 Foundations of Computing I" });
    return norm(dialog);
  }

  it("AC-17 shows one line after Prerequisites", async () => {
    const t = await dialogText([["CSE 122"]]);
    expect(t).toContain("Recommended first: CSE 122");
    expect(occurrences(t, "Recommended first")).toBe(1);
    expect(t.indexOf("Recommended first")).toBeGreaterThan(t.indexOf("Prerequisites:"));
  });

  it("AC-17 shows no line when there are none", async () => {
    expect(await dialogText([])).not.toContain("Recommended first");
  });

  it.each([
    [[["MATH 208"], ["CSE 446"]], "MATH 208 and CSE 446"],
    [[["CSE 451", "CSE 452"]], "CSE 451 or CSE 452"],
    [[["CSE 451", "CSE 452"], ["MATH 208"]], "(CSE 451 or CSE 452) and MATH 208"],
  ])("AC-17 formats %j like prerequisites", async (groups, text) => {
    expect(await dialogText(groups)).toContain(`Recommended first: ${text}`);
  });
});
