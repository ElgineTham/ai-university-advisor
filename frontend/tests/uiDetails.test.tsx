/** specs/website-redesign.md, sections 10 and 11: AC-10, AC-14, AC-15, AC-17, AC-21. */
import userEvent from "@testing-library/user-event";
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "../src/App";
import { CS_MAJOR, HCDE_MAJOR } from "./fixtures";
import {
  classButton, deferred, fireEvent, groupButton, jsonResponse, mockApi, norm, okJson, screen,
  settle, ui, within,
} from "./helpers";
import {
  COURSES, allMarks, button, click, fullName, noFit, okPlan, planOf, planned, planIds,
  serverError, setSlider, slider, switchMajor, tab, tick, titleOf, itSendsAt400,
} from "./redesign";

const PLAN = planOf([
  ["AU2026", ["CSE 121", "MATH 124"], ["A&H"]],
  ["WI2027", ["CSE 122", "MATH 125"]],
  ["SP2027", ["CSE 123"]],
  ["AU2027", ["CSE 311"]],
  ["WI2028", ["CSE 312", "CSE 332"]],
]);
const LINKS: Record<string, object> = {
  "CSE 311": {
    prereqs: [["CSE 123", "CSE 143"], ["MATH 125", "MATH 135"]],
    recommended: [["CSE 122"]],
    unlocks: ["CSE 332", "CSE 312", "CSE 421"],
  },
  "CSE 123": { prereqs: [["CSE 122"]], unlocks: ["CSE 311", "CSE 332"] },
  "CSE 332": { prereqs: [["CSE 123"]], unlocks: [] },
  "MATH 124": { prereqs: [], unlocks: ["MATH 125"] },
  "CSE 121": { prereqs: [], unlocks: ["ZZZ 900"], recommended: [["ZZZ 100"]] },
};
const detailsOf = (id: string) => ({
  id,
  title: titleOf(id),
  credits: 4,
  prereqs: [] as string[][],
  recommended: [] as string[][],
  offered: ["AU", "WI"],
  gen_ed: ["RSN"],
  unlocks: [] as string[],
  ...(LINKS[id] ?? {}),
});
const details = (id: string) => okJson(detailsOf(id));

const panelOf = (id: string) =>
  screen.queryByRole("region", { name: new RegExp(`^${id}(?!\\d)`) });
const panel = (id: string) => panelOf(id)!;
const anyPanel = () => screen.queryAllByRole("region", { name: /^[A-Z ]+ \d{3}/ });
const open = (id: string) => click(classButton(id));
const closeButton = (id: string) => within(panel(id)).getByRole("button", { name: "Close" });
const shown = (plan = PLAN, opts = {}) => planned({ plan: () => okPlan(plan), details, ...opts });
const follows = (a: Node, b: Node) =>
  Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

const BEFORE = "Before this, in your plan";
const AFTER = "After this, in your plan";
const SUGGESTION = "This is a suggestion. Other classes count too.";

const idsOf = (buttons: Element[]) => buttons.map((b) => norm(b).match(/^[A-Z ]+ \d+/)![0]);
/** The buttons (and, if there are none, the "None") that belong to one of the two lists. */
function list(id: string, label: string) {
  const region = panel(id);
  const all = Array.from(region.querySelectorAll("*"));
  const leaf = (text: string) => all.filter((e) => norm(e) === text).at(-1);
  const named = within(region).queryByRole("list", { name: label });
  if (named) {
    return { ids: idsOf(within(named).queryAllByRole("button")), text: norm(named) };
  }
  const title = leaf(label);
  expect(title, `the title "${label}"`).toBeDefined();
  const stop = leaf(label === BEFORE ? AFTER : BEFORE);
  const end = stop && follows(title!, stop) ? stop : undefined;
  const found = all.find(
    (e) =>
      follows(title!, e) && !title!.contains(e) && !e.contains(title!) &&
      (!end || follows(e, end)) && (e.matches("ul,ol,[role=list]") || norm(e) === "None"),
  );
  expect(found, `a list or "None" under "${label}"`).toBeDefined();
  return { ids: idsOf(Array.from(found!.querySelectorAll("button"))), text: norm(found!) };
}
function expectLists(id: string, before: string[], after: string[]) {
  for (const [label, ids] of [[BEFORE, before], [AFTER, after]] as const) {
    const got = list(id, label);
    expect(got.ids, label).toEqual(ids);
    if (ids.length) expect(got.text).not.toContain("None");
    else expect(got.text).toContain("None");
  }
}
const listButton = (id: string, target: string) =>
  within(panel(id)).getByRole("button", { name: new RegExp(`^${target}(?!\\d)`) });
const pressed = () =>
  planIds().filter((id) => classButton(id).getAttribute("aria-pressed") === "true");

itSendsAt400();

describe("AC-10 details beside the plan", () => {
  it("AC-10 a region named by id and title, not a modal dialog, with the facts", async () => {
    const { api } = await shown();
    await open("CSE 311");
    const region = screen.getByRole("region", { name: fullName("CSE 311") });
    const text = norm(region);
    for (const fact of [
      "4 credits",
      "Offered: Autumn, Winter",
      "Prerequisites: (CSE 123 or CSE 143) and (MATH 125 or MATH 135)",
      "Recommended first: CSE 122",
      "Unlocks: CSE 332, CSE 312, CSE 421",
      "Counts toward: Reasoning",
    ]) expect(text).toContain(fact);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelector('[aria-modal="true"]')).toBeNull();
    expect(screen.getByRole("table").closest("[inert],[aria-hidden=true]")).toBeNull();
    expect(api.urls().filter((u) => u.endsWith("/courses/CSE%20311"))).toHaveLength(1);
  });

  it("AC-10 Loading… until the answer; no marks before it", async () => {
    const d = deferred<Response>();
    await shown(PLAN, { details: () => d.promise });
    await open("CSE 311");
    expect(norm(panel("CSE 311"))).toContain("Loading…");
    expect(allMarks()).toEqual({});
    d.resolve(details("CSE 311"));
    await tick();
    expect(norm(panel("CSE 311"))).not.toContain("Loading…");
  });

  it("AC-10 Before and After in the plan: direct links only", async () => {
    await shown();
    await open("CSE 311");
    // MATH 124 unlocks MATH 125, but isn't a direct link of CSE 311
    expect(allMarks()).toEqual({
      "CSE 122": ["Before"],
      "CSE 123": ["Before"],
      "MATH 125": ["Before"],
      "CSE 312": ["After"],
      "CSE 332": ["After"],
    });
  });

  it("AC-10 only the open class is aria-pressed", async () => {
    await shown();
    expect(pressed()).toEqual([]);
    await open("CSE 311");
    expect(pressed()).toEqual(["CSE 311"]);
    await open("CSE 123");
    expect(pressed()).toEqual(["CSE 123"]);
  });

  it("AC-10 the two lists, in plan order", async () => {
    await shown();
    await open("CSE 311");
    expectLists("CSE 311", ["CSE 122", "MATH 125", "CSE 123"], ["CSE 312", "CSE 332"]);
  });

  it("AC-10 a click in a list opens that class, and on from there", async () => {
    await shown();
    await open("CSE 311");
    await click(listButton("CSE 311", "CSE 123"));
    expect(panelOf("CSE 311")).toBeNull();
    expect(screen.getByRole("region", { name: fullName("CSE 123") })).toBeInTheDocument();
    expect(pressed()).toEqual(["CSE 123"]);
    expect(allMarks()).toEqual({
      "CSE 122": ["Before"], "CSE 311": ["After"], "CSE 332": ["After"],
    });
    expectLists("CSE 123", ["CSE 122"], ["CSE 311", "CSE 332"]);
    await click(listButton("CSE 123", "CSE 332"));
    expectLists("CSE 332", ["CSE 123"], []);
    expect(allMarks()).toEqual({ "CSE 123": ["Before"] });
    expect(anyPanel()).toHaveLength(1);
  });

  it("AC-10 clicking another class in the plan switches", async () => {
    await shown();
    await open("CSE 311");
    await open("MATH 124");
    expect(anyPanel()).toHaveLength(1);
    expect(screen.getByRole("region", { name: fullName("MATH 124") })).toBeInTheDocument();
    expect(allMarks()).toEqual({ "MATH 125": ["After"] });
  });

  it.each([
    ["a suggested class", ["CSE 311", "MATH 124"], true],
    ["another class is suggested", ["MATH 124"], false],
    ["nothing suggested", undefined, false],
  ])("AC-10 the suggestion line: %s", async (_n, suggested, there) => {
    await shown({ ...PLAN, ...(suggested ? { suggested } : {}) } as typeof PLAN);
    await open("CSE 311");
    expect(norm(panel("CSE 311")).includes(SUGGESTION)).toBe(there);
  });

  it.each([
    ["the same class again", async () => click(classButton("CSE 311"))],
    ["Close", async () => click(closeButton("CSE 311"))],
    ["Escape", async () => {
      fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape", code: "Escape" });
      await tick();
    }],
  ])("AC-10 %s closes it, removes the marks and focuses the class", async (_n, close) => {
    await shown();
    await open("CSE 311");
    closeButton("CSE 311").focus();
    await close();
    expect(anyPanel()).toHaveLength(0);
    expect(allMarks()).toEqual({});
    expect(pressed()).toEqual([]);
    expect(classButton("CSE 311")).toHaveFocus();
  });

  it("AC-10 Escape works with the focus on the plan", async () => {
    await shown();
    await open("CSE 311");
    classButton("MATH 124").focus();
    fireEvent.keyDown(classButton("MATH 124"), { key: "Escape", code: "Escape" });
    await tick();
    expect(anyPanel()).toHaveLength(0);
    expect(classButton("CSE 311")).toHaveFocus();
  });

  it("AC-10 after moving through the lists, Close focuses the last open class", async () => {
    await shown();
    await open("CSE 311");
    await click(listButton("CSE 311", "CSE 123"));
    await click(closeButton("CSE 123"));
    expect(classButton("CSE 123")).toHaveFocus();
  });

  it("AC-10 the plan stays usable: the slider updates it and Download works", async () => {
    const { api } = await shown();
    await open("CSE 311");
    expect(button("Download CSV")).toBeEnabled();
    setSlider(16);
    await tick(401);
    expect(api.posts()).toHaveLength(2);
    expect(panelOf("CSE 311")).not.toBeNull();
  });

  it("AC-10 loaded details aren't requested again", async () => {
    const { api } = await shown();
    const gets = (id: string) =>
      api.urls().filter((u) => u.endsWith(`/courses/${encodeURIComponent(id)}`)).length;
    await open("CSE 311");
    await open("CSE 123");
    await open("CSE 311");
    await open("CSE 311"); // closes
    await open("CSE 311");
    expect(gets("CSE 311")).toBe(1);
    expect(gets("CSE 123")).toBe(1);
    expect(norm(panel("CSE 311"))).toContain("Recommended first: CSE 122");
    setSlider(16);
    await tick(401);
    expect(gets("CSE 311")).toBe(1);
  });
});

describe("AC-15 late details", () => {
  async function two() {
    const pending: Record<string, ReturnType<typeof deferred<Response>>> = {};
    const ctx = await shown(PLAN, {
      details: (id: string) => (pending[id] = deferred<Response>()).promise,
    });
    const answer = async (id: string, response: Response = details(id)) => {
      pending[id].resolve(response);
      await tick();
    };
    await open("CSE 311");
    await open("MATH 124");
    return { ...ctx, answer };
  }

  it.each([
    ["details", () => details("CSE 311")],
    ["an error", () => serverError()],
  ])("AC-15 the newer class answers first, then %s for the old one is ignored", async (_n, old) => {
    const { answer } = await two();
    await answer("MATH 124");
    await answer("CSE 311", old());
    expect(panelOf("CSE 311")).toBeNull();
    expect(anyPanel()).toHaveLength(1);
    expect(norm(panel("MATH 124"))).not.toContain("Couldn't load course details.");
    expect(norm(panel("MATH 124"))).not.toContain("Recommended first");
    expect(allMarks()).toEqual({ "MATH 125": ["After"] });
  });

  it("AC-15 the old class answers first: the open one keeps loading", async () => {
    const { answer } = await two();
    await answer("CSE 311");
    expect(norm(panel("MATH 124"))).toContain("Loading…");
    expect(allMarks()).toEqual({});
    await answer("MATH 124");
    expect(allMarks()).toEqual({ "MATH 125": ["After"] });
  });

  it("AC-15 an answer after closing opens nothing", async () => {
    const { answer } = await two();
    await click(closeButton("MATH 124"));
    await answer("MATH 124");
    await answer("CSE 311");
    expect(anyPanel()).toHaveLength(0);
    expect(allMarks()).toEqual({});
  });
});

describe("AC-14 details that fail", () => {
  it.each([
    ["500", () => serverError()],
    ["404", () => jsonResponse(404, { error: "unknown_course", message: "no" })],
    ["network", () => {
      const p = Promise.reject(new TypeError("Failed to fetch"));
      p.catch(() => {});
      return p as Promise<Response>;
    }],
  ])("AC-14 %s: today's text, no marks, the plan stays usable", async (_n, fail) => {
    const { api } = await shown(PLAN, { details: fail });
    await open("CSE 311");
    expect(norm(panel("CSE 311"))).toContain("Couldn't load course details.");
    expect(allMarks()).toEqual({});
    setSlider(16);
    await tick(401);
    expect(api.posts()).toHaveLength(2);
    await click(closeButton("CSE 311"));
    expect(anyPanel()).toHaveLength(0);
    expect(classButton("CSE 311")).toHaveFocus();
  });

  it("AC-14 failed details are asked for again (inferred: nothing was loaded)", async () => {
    let n = 0;
    await shown(PLAN, { details: (id: string) => (n++ === 0 ? serverError() : details(id)) });
    await open("CSE 311");
    await click(closeButton("CSE 311"));
    await open("CSE 311");
    expect(norm(panel("CSE 311"))).toContain("4 credits");
  });

  it("AC-14 without the course list: region has id and title, the plan ids alone", async () => {
    await shown(PLAN, { courses: "http500" });
    await open("CSE 311");
    expect(screen.getByRole("region", { name: fullName("CSE 311") })).toBeInTheDocument();
    expect(classButton("CSE 311")).toHaveAccessibleName("CSE 311");
    expect(classButton("CSE 122")).toHaveAccessibleName("CSE 122 Before");
  });
});

describe("AC-17 the open class and updates", () => {
  async function updated(second: typeof PLAN | "nofit") {
    let n = 0;
    const ctx = await planned({
      plan: () => (n++ === 0 ? okPlan(PLAN) : second === "nofit" ? noFit() : okPlan(second)),
      details,
    });
    await open("CSE 311");
    setSlider(16);
    await tick(401);
    return ctx;
  }
  const without = planOf([
    ["AU2026", ["CSE 121", "MATH 124"]],
    ["WI2027", ["CSE 122", "MATH 125"]],
    ["SP2027", ["CSE 123"]],
  ]);
  const moved = planOf([
    ["AU2026", ["CSE 121", "MATH 124"], ["A&H"]],
    ["WI2027", ["CSE 122", "MATH 125"]],
    ["SP2027", ["CSE 123"]],
    ["AU2027", []],
    ["WI2028", ["CSE 311"]],
    ["SP2028", ["CSE 312"]],
  ]);

  it.each([
    ["removes it", without],
    ["doesn't fit", "nofit" as const],
    ["leaves no quarters", planOf([])],
  ])("AC-17 an update that %s closes the region", async (_n, second) => {
    await updated(second);
    expect(anyPanel()).toHaveLength(0);
  });

  it("AC-17 after it is removed there are no Before or After marks left", async () => {
    await updated(without);
    expect(allMarks()).toEqual({});
    expect(pressed()).toEqual([]);
  });

  it("AC-17 a removed class doesn't reopen when it is planned again", async () => {
    let n = 0;
    await planned({ plan: () => okPlan([PLAN, without, PLAN][n++]), details });
    await open("CSE 311");
    setSlider(16);
    await tick(401);
    setSlider(17);
    await tick(401);
    expect(anyPanel()).toHaveLength(0);
    expect(pressed()).toEqual([]);
  });

  it("AC-10 focus in the region goes to the plan's heading when the class is removed (literal reading)", async () => {
    let n = 0;
    const d = deferred<Response>();
    await planned({ plan: () => (n++ === 0 ? okPlan(PLAN) : d.promise), details });
    await open("CSE 311");
    setSlider(16);
    await tick(401);
    closeButton("CSE 311").focus();
    d.resolve(okPlan(without));
    await tick();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Your plan" }));
  });

  it("AC-17 it moves: the region stays, the class is Moved, the marks are updated", async () => {
    await updated(moved);
    expect(panelOf("CSE 311")).not.toBeNull();
    expect(pressed()).toEqual(["CSE 311"]);
    expect(allMarks()).toEqual({
      "CSE 122": ["Before"],
      "CSE 123": ["Before"],
      "MATH 125": ["Before"],
      "CSE 311": ["Moved"],
      "CSE 312": ["After", "Moved"],
    });
    expectLists("CSE 311", ["CSE 122", "MATH 125", "CSE 123"], ["CSE 312"]);
  });

  it("AC-17 New and Moved stand next to Before and After", async () => {
    let n = 0;
    const first = planOf([["AU2026", ["CSE 123"]], ["WI2027", ["CSE 311"]]]);
    const second = planOf([
      ["AU2026", []], ["WI2027", ["CSE 123", "CSE 122"]], ["SP2027", ["CSE 311"]],
      ["AU2027", ["CSE 312"]],
    ]);
    await planned({ plan: () => okPlan(n++ === 0 ? first : second), details });
    await open("CSE 311");
    expectLists("CSE 311", ["CSE 123"], []);
    setSlider(16);
    await tick(401);
    expect(allMarks()).toEqual({
      "CSE 123": ["Before", "Moved"],
      "CSE 122": ["Before", "New"],
      "CSE 311": ["Moved"],
      "CSE 312": ["After", "New"],
    });
    expectLists("CSE 311", ["CSE 123", "CSE 122"], ["CSE 312"]);
  });

  it.each([
    ["it is the only class", planOf([["AU2026", ["CSE 311"]]]), "CSE 311"],
    ["it has no links", PLAN, "CSE 122"],
    ["its links aren't planned", PLAN, "CSE 121"],
  ])("AC-17 %s: both lists say None, no marks", async (_n, plan, id) => {
    await shown(plan);
    await open(id);
    expectLists(id, [], []);
    expect(allMarks()).toEqual({});
    expect(pressed()).toEqual([id]);
  });

  it("AC-17 completed or unplanned links aren't listed", async () => {
    await shown(planOf([["AU2026", ["CSE 123"]], ["WI2027", ["CSE 311"]]]));
    await open("CSE 311");
    expectLists("CSE 311", ["CSE 123"], []);
    expect(norm(panel("CSE 311"))).toContain("Unlocks: CSE 332, CSE 312, CSE 421");
  });

  // CSE 311: prerequisites CSE 123 and MATH 125, recommended CSE 122, unlocks CSE 312 and CSE 332.
  // Here every one of them is planned on the wrong side of it, or in its quarter.
  const wrongSide = planOf([
    ["AU2026", ["CSE 312"]],
    ["WI2027", ["MATH 125", "CSE 311", "CSE 332"]],
    ["SP2027", ["CSE 123", "CSE 122"]],
  ]);

  it("AC-17 a link in the same quarter or on the wrong side has no Before or After", async () => {
    await shown(wrongSide);
    await open("CSE 311");
    expect(allMarks()).toEqual({});
    expect(pressed()).toEqual(["CSE 311"]);
  });

  it("AC-17 the two lists leave those links out too (literal reading)", async () => {
    await shown(wrongSide);
    await open("CSE 311");
    expectLists("CSE 311", [], []);
    expect(norm(panel("CSE 311"))).toContain("Unlocks: CSE 332, CSE 312, CSE 421");
  });

  it("section 10: opening details moves focus to Close", async () => {
    await shown();
    await open("CSE 311");
    expect(document.activeElement).toBe(closeButton("CSE 311"));
  });

  it("section 10: focus is on Close while the details are still loading", async () => {
    await shown(PLAN, { details: () => deferred<Response>().promise });
    await open("CSE 311");
    expect(document.activeElement).toBe(closeButton("CSE 311"));
  });

  it("AC-16 switching majors closes the region", async () => {
    await shown();
    await open("CSE 311");
    await switchMajor("hcde");
    expect(anyPanel()).toHaveLength(0);
  });
});

describe("AC-21 keyboard alone", () => {
  type User = ReturnType<typeof userEvent.setup>;
  async function tabTo(user: User, target: () => HTMLElement) {
    for (let i = 0; i < 150; i++) {
      if (document.activeElement === target()) return;
      await user.tab();
    }
    throw new Error("not reachable with Tab: " + norm(target()));
  }

  it("AC-21 start page to plan to details and back", async () => {
    window.history.replaceState(null, "", "/");
    const api = mockApi({
      courses: COURSES, majors: [CS_MAJOR, HCDE_MAJOR], plan: () => okPlan(PLAN), details,
    });
    const user = userEvent.setup();
    render(<App />);
    const wait = async () => {
      await settle();
      await settle();
    };
    await wait();
    await tabTo(user, () => button(CS_MAJOR.title));
    await user.keyboard("{Enter}");
    await wait();
    await tabTo(user, () => tab("Plan"));
    await user.keyboard("{Enter}");
    await tabTo(user, () => groupButton("When")!);
    await tabTo(user, () => screen.getByRole("combobox", { name: "Start quarter" }));
    await tabTo(user, () => button("Next: What you've finished"));
    await user.keyboard("{Enter}");
    await tabTo(user, () => screen.getByRole("combobox", { name: "Courses already taken" }));
    await tabTo(user, () => screen.getByRole("button", { name: "Advanced" }));
    await tabTo(user, () => button("Next: Where you start"));
    await user.keyboard(" ");
    await tabTo(user, () =>
      screen.getByRole("combobox", { name: "Where are you starting in programming?" }));
    await tabTo(user, () => slider());
    await tabTo(user, () => ui.summer());
    await tabTo(user, () => ui.build());
    await user.keyboard("{Enter}");
    await wait();
    expect(api.posts()).toHaveLength(1);
    await tabTo(user, () => classButton("CSE 311"));
    await user.keyboard("{Enter}");
    await wait();
    expect(panelOf("CSE 311")).not.toBeNull();
    await tabTo(user, () => listButton("CSE 311", "CSE 123"));
    await user.keyboard("{Enter}");
    await wait();
    await tabTo(user, () => closeButton("CSE 123"));
    await user.keyboard("{Enter}");
    await wait();
    expect(anyPanel()).toHaveLength(0);
    expect(classButton("CSE 123")).toHaveFocus();
    await user.keyboard(" ");
    await wait();
    expect(panelOf("CSE 123")).not.toBeNull();
    await user.keyboard("{Escape}");
    await wait();
    expect(anyPanel()).toHaveLength(0);
    expect(classButton("CSE 123")).toHaveFocus();
    await tabTo(user, () => tab("Chat"));
    for (const el of document.querySelectorAll("[tabindex]")) {
      expect(Number(el.getAttribute("tabindex"))).toBeLessThanOrEqual(0);
    }
    expect(HCDE_MAJOR.id).toBe("hcde");
  });
});
