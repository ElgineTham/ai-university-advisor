/** Shared helpers and fixtures for the tests of specs/website-redesign.md (the ui*.test.tsx files). */
import { act, render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import App from "../src/App";
import { CS_AREAS, CS_MAJOR, HCDE_MAJOR, feasible } from "./fixtures";
import {
  classButton, deferred, findInGroups, fireEvent, jsonResponse, mockApi, norm, okJson, screen,
  settle, ui, within, type ApiOpts,
} from "./helpers";

export const NOW = new Date("2026-12-19T12:00:00");
export const DOESNT_FIT = "This plan doesn't fit";
export const FIX_FIELD = "Fix the marked field to update the plan.";
export const UPDATES = "The plan updates as you change things.";
export const CHECKING = "Checking higher credit limits…";
export const NONE_TO_20 = "It doesn't fit with 20 credits per quarter either.";
export const FALLBACK = "Try more credits per quarter or a later graduation date.";
export const NETWORK = "Can't reach the planner API at http://127.0.0.1:8000. Is it running?";
export const NOTHING_LEFT = "You've already met every requirement. Nothing left to plan.";
export const fitsWith = (n: number) => `It fits with up to ${n} credits per quarter.`;
export const autoUsed = (asked: number, found: number) =>
  `${asked} credits per quarter doesn't fit, so this plan uses up to ${found}.`;
export const BUILDING = "Building your plan…";

// ---------- courses, plans, majors ----------

export const COURSES = [
  ["CSE 121", "Introduction to Computer Programming I"],
  ["CSE 122", "Introduction to Computer Programming II"],
  ["CSE 123", "Introduction to Computer Programming III"],
  ["CSE 311", "Foundations of Computing I"],
  ["CSE 312", "Foundations of Computing II"],
  ["CSE 332", "Data Structures and Parallelism"],
  ["MATH 124", "Calculus with Analytic Geometry I"],
  ["MATH 125", "Calculus with Analytic Geometry II"],
].map(([id, title]) => ({ id, title, credits: 4 }));
export const titleOf = (id: string) => COURSES.find((c) => c.id === id)!.title;
export const fullName = (id: string) => `${id} ${titleOf(id)}`;

type Row = [term: string, courses: string[], slots?: string[]];
export function planOf(rows: Row[], extra: object = {}) {
  const quarters = rows.map(([term, courses, slots = []]) => ({
    term, courses, slots, credits: 4 * (courses.length + slots.length),
  }));
  return {
    degree_name: "Test",
    quarters,
    ignored_completed: [] as string[],
    total_credits: quarters.reduce((n, q) => n + q.credits, 0),
    ...extra,
  };
}
export const BASIC = planOf([
  ["AU2026", ["CSE 121", "MATH 124"], ["A&H"]],
  ["WI2027", ["CSE 122"], ["SSc"]],
  ["SP2027", ["CSE 123"], []],
]);
export const okPlan = (plan: object, top: object = {}) => okJson({ ...feasible(plan), ...top });
export const NOFIT = {
  feasible: false, message: "x", unscheduled: ["CSE 332"], unscheduled_slots: ["A&H"],
};
export const noFit = () => okJson(NOFIT);

export const SEQUENCE = {
  id: "chemistry",
  question: "Which chemistry sequence do you want?",
  choices: [
    { id: "full", label: "Full organic series: 6 courses, keeps most options open" },
    { id: "short", label: "Short series: CHEM 120, 220 and 221" },
  ],
};
export const MATH_POINT = {
  id: "math",
  question: "Where are you starting in math?",
  default: "MATH 124",
  options: [
    { course: "MATH 120", label: "Precalculus" },
    { course: "MATH 124", label: "Calculus" },
  ],
};
export const CHEM_POINT = {
  id: "chemistry",
  question: "Where are you starting in chemistry?",
  default: "CHEM 142",
  options: [
    { course: "CHEM 110", label: "Preparation for general chemistry" },
    { course: "CHEM 142", label: "General chemistry" },
  ],
};
export const BIO_ADMISSION = {
  question: "Are you already admitted to the Biology major?",
  default: "other",
  options: [
    { id: "admitted", label: "Yes, I'm in Biology" },
    { id: "other", label: "Not yet" },
  ],
};
/** A major with every kind of question. */
export const BIO = {
  id: "biology", short: "Biology", title: "Biology", draft: true,
  examples: ["bio one", "bio two", "bio three"],
  advising: { label: "Contact Biology advising", url: "https://example.edu/bio" },
  starting_points: [MATH_POINT, CHEM_POINT] as unknown[],
  admission: BIO_ADMISSION as unknown,
  areas: CS_AREAS,
  sequences: [SEQUENCE] as unknown[],
};
export const MAJORS = [BIO, CS_MAJOR, HCDE_MAJOR];
export type Id = "biology" | "cs" | "hcde";

/** What an untouched form sends, per the older specs, with today's slider default. */
export const defaultBody = (id: Id) => ({
  start: "AU2026",
  graduate_by: "SP2030",
  completed: [] as string[],
  max_credits: 15,
  include_summer: false,
  major: id,
  ...(id === "cs" ? { starting_points: { programming: "CSE 121" } } : {}),
  ...(id === "hcde" ? { admission: "other" } : {}),
  ...(id === "biology"
    ? { admission: "other", starting_points: { math: "MATH 124", chemistry: "CHEM 142" } }
    : {}),
});

// ---------- the page ----------

export interface StartOpts extends ApiOpts {
  search?: string;
  /** Open the Plan section by clicking it (the default). */
  toPlan?: boolean;
}

export async function start({ search = "?major=cs", toPlan = true, ...opts }: StartOpts = {}) {
  window.history.replaceState(null, "", "/" + search);
  const api = mockApi({ courses: COURSES, majors: MAJORS, ...opts });
  const view = render(<App />);
  await settle();
  await settle();
  if (toPlan && screen.queryByRole("navigation")) {
    fireEvent.click(tab("Plan"));
    await settle();
  }
  return { api, view };
}

const realImmediate = setImmediate;
const drain = async () => {
  for (let i = 0; i < 6; i++) await new Promise((r) => realImmediate(r));
};

function timersAreFake() {
  const before = vi.getTimerCount();
  const id = setTimeout(() => {}, 1);
  const counted = vi.getTimerCount() > before;
  clearTimeout(id);
  return counted;
}

/** Fake timers from here on. setImmediate stays real, so responses can be read. */
export function fake() {
  if (timersAreFake()) return;
  // tests/setup.ts already fakes Date; vitest ignores a second call unless real timers come first
  vi.useRealTimers();
  vi.useFakeTimers({
    toFake: [
      "setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date", "performance",
      "requestAnimationFrame", "cancelAnimationFrame",
    ],
  });
  vi.setSystemTime(NOW);
  if (!timersAreFake()) throw new Error("test harness: setTimeout is not faked");
}

/** Let `ms` of fake time pass, and let resolved responses be handled. */
export async function tick(ms = 0) {
  if (!timersAreFake()) throw new Error("test harness: call fake() first, the clock is real");
  await act(async () => {
    await drain();
    await vi.advanceTimersByTimeAsync(ms);
    await drain();
  });
}

export async function click(el: Element) {
  fireEvent.click(el);
  await tick();
}
export const button = (name: string | RegExp) => screen.getByRole("button", { name });
export const maybeButton = (name: string | RegExp) => screen.queryByRole("button", { name });
export const press = (name: string | RegExp) => click(button(name));

export const tab = (name: "Chat" | "Plan") =>
  within(screen.getByRole("navigation")).getByRole("button", { name });

export const slider = () =>
  screen.getByRole("slider", { name: "Credits per quarter" }) as HTMLInputElement;
export function setValue(el: Element, value: string | number) {
  fireEvent.change(el, { target: { value: String(value) } });
}
export const setSlider = (n: number) => setValue(slider(), n);
export const select = (name: string) => {
  const el = findInGroups(() => screen.queryByRole("combobox", { name }));
  if (!el) throw new Error("no select " + name);
  return el as HTMLSelectElement;
};

export function pickCourse(id: string) {
  setValue(ui.combo(), id);
  const option = within(screen.getByRole("listbox"))
    .getAllByRole("option")
    .find((o) => norm(o).startsWith(id))!;
  fireEvent.mouseDown(option);
  fireEvent.mouseUp(option);
  fireEvent.click(option);
}

export async function switchMajor(id: Id, answer: "Switch" | "Cancel" = "Switch") {
  setValue(screen.getByRole("combobox", { name: "Major" }), id);
  await tick();
  const dialog = screen.queryByRole("dialog") ?? screen.queryByRole("alertdialog");
  if (dialog) await click(within(dialog).getByRole("button", { name: answer }));
}

/** Press "Build plan" and wait for the answer. Call fake() first. */
export const build = () => press("Build plan");

/** Open the Plan section with fake timers and a first plan on screen. */
export async function planned(opts: StartOpts = {}) {
  const ctx = await start({ plan: () => okPlan(BASIC), ...opts });
  fake();
  await build();
  return ctx;
}

// ---------- answers under the test's control ----------

/** POST /plan that is answered only when the test says so. */
export function held() {
  const calls: ReturnType<typeof deferred<Response>>[] = [];
  const plan = () => {
    const d = deferred<Response>();
    calls.push(d);
    return d.promise;
  };
  async function answer(i: number, response: Response | Promise<Response>) {
    if (!calls[i]) throw new Error(`request ${i} was not sent (${calls.length} were)`);
    calls[i].resolve(response as Response);
    await tick();
  }
  return { plan, calls, answer };
}

export const rejected = () => {
  const p = Promise.reject(new TypeError("Failed to fetch"));
  p.catch(() => {});
  return p as Promise<Response>;
};
export const serverError = () => jsonResponse(500, { detail: "down" });
export const invalid = (message: string) =>
  jsonResponse(422, { error: "invalid_input", message });

// ---------- reading the results ----------

/** Whether some element says exactly `text`, also when parts of it are marked up. */
export const says = (text: string) =>
  screen.queryAllByText(text).length > 0 ||
  Array.from(document.body.querySelectorAll("*")).some((e) => norm(e) === text);
export const doesntFit = () => screen.queryByRole("heading", { name: DOESNT_FIT });

export const resultsText = () => norm(ui.results());
export const table = () => within(ui.results()).getByRole("table");
export const noTable = () => screen.queryByRole("table") === null;
export const rows = () => within(table()).getAllByRole("row").slice(1);
export const cells = (row: Element) => Array.from(row.querySelectorAll("td,th")) as HTMLElement[];
export const row = (term: string) => rows().find((r) => norm(cells(r)[0]) === term)!;
export const planIds = () =>
  rows().flatMap((r) =>
    within(cells(r)[1]).queryAllByRole("button").map((b) => norm(b).match(/^[A-Z ]+ \d+/)![0]),
  );

export const SENTENCE =
  /\d+ class(es)? (added|removed|moved)|Only gen-eds and electives changed\.|Same plan as before\./;
export const politeRegions = () =>
  Array.from(document.querySelectorAll('[aria-live="polite"], [role="status"]')) as HTMLElement[];
/** The change sentence, from a polite live region; null if there is none anywhere. */
export function sentence(): string | null {
  const region = politeRegions().find((e) => SENTENCE.test(norm(e)));
  if (region) return norm(region);
  if (SENTENCE.test(norm(document.body))) {
    throw new Error("a change sentence is on the page but not in a polite live region");
  }
  return null;
}

/** The words after "<id> <title>" in the class's button: the marks, sorted. */
export function marks(id: string, name?: string): string[] {
  const el = classButton(id);
  const base = name ?? fullName(id);
  const rest = norm(el).replace(base, "");
  const found = ["New", "Moved", "Before", "After"].filter((w) => rest.includes(w));
  // the marks are separate words of the accessible name, after id and title
  const tail = found.length ? `(\\s+(${found.join("|")})){${found.length}}` : "";
  expect(el).toHaveAccessibleName(new RegExp(`^${base}${tail}$`));
  return found.sort();
}
export const allMarks = () =>
  Object.fromEntries(planIds().map((id) => [id, marks(id)]).filter(([, m]) => m.length));

/**
 * The control for the tests that say "nothing is sent": in the same file, under the same fake
 * clock, a change is sent, at 400 ms and not before.
 */
export function itSendsAt400() {
  it("control: the fake clock runs, a change is sent at 400 ms and not at 399", async () => {
    const { api } = await planned();
    setSlider(16);
    await tick(399);
    expect(api.posts()).toHaveLength(1);
    await tick(1);
    expect(api.bodies()).toEqual([defaultBody("cs"), { ...defaultBody("cs"), max_credits: 16 }]);
  });
}
