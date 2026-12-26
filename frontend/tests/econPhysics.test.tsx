/**
 * specs/econ-physics.md, website: AC-20 to AC-23. AC ids in test names are from that spec.
 * The API is mocked; the /majors entries follow section 3 and `foreign_language` of section 5.
 */
import { act, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../src/App";
import { CS_AREAS, CS_MAJOR, HCDE_MAJOR, feasible } from "./fixtures";
import {
  classButton, mockApi, norm, okJson, openGroup, screen, selectIn, settle, ui, within,
  type ApiOpts, type User,
} from "./helpers";

const MATH_Q = "Where are you starting in math?";
const MATH_POINT = {
  id: "math",
  question: MATH_Q,
  default: "MATH 124",
  options: [
    { course: "MATH 120", label: "Precalculus" },
    { course: "MATH 124", label: "Calculus" },
  ],
};
const newMajor = (id: string, short: string, admission: object) => ({
  id,
  short,
  title: short,
  draft: true,
  examples: [`${short} plan example`, `${short} prerequisite example`, `${short} admission example`],
  advising: { label: `Contact ${short} advising`, url: `https://example.edu/${id}` },
  starting_points: [MATH_POINT],
  admission,
  areas: CS_AREAS,
  foreign_language: 15 as number | null,
});
const ECON = newMajor("econ", "Economics", {
  question: "Are you already admitted to the Economics major?",
  default: "other",
  options: [
    { id: "admitted", label: "Yes" },
    { id: "other", label: "Not yet" },
  ],
});
const PHYSICS = newMajor("physics", "Physics", {
  question: "Are you already admitted to the Physics major?",
  default: "standard",
  options: [
    { id: "admitted", label: "Yes" },
    { id: "standard", label: "Not yet, applying after the first-year series" },
    { id: "early", label: "Not yet, applying early (grades of about 3.2 or higher)" },
  ],
});
const FOUR = [
  { ...CS_MAJOR, foreign_language: 15 },
  ECON,
  { ...HCDE_MAJOR, foreign_language: null },
  PHYSICS,
];
type Id = "cs" | "econ" | "hcde" | "physics";

const PLANS = {
  econ: {
    courses: [
      ["ECON 200", "Introduction to Microeconomics", 5],
      ["ECON 201", "Introduction to Macroeconomics", 5],
      ["MATH 124", "Calculus with Analytic Geometry I", 5],
      ["ECON 382", "Introduction to Econometric Methods", 5],
    ],
  },
  physics: {
    courses: [
      ["PHYS 121", "Mechanics", 5],
      ["MATH 124", "Calculus with Analytic Geometry I", 5],
      ["PHYS 224", "Thermal Physics", 3],
      ["PHYS 294", "Physics Career Seminar", 1],
    ],
  },
} as const;

function planOf(id: "econ" | "physics", extra: object = {}) {
  const c = PLANS[id].courses;
  return {
    degree_name: id,
    quarters: [
      { term: "AU2026", courses: [c[0][0], c[1][0]], slots: ["SSc"], credits: 15 },
      { term: "WI2027", courses: [c[2][0], c[3][0]], slots: ["ELECTIVE"], credits: 11 },
    ],
    ignored_completed: [] as string[],
    total_credits: 26,
    ...extra,
  };
}
const courseList = (id: "econ" | "physics") =>
  PLANS[id].courses.map(([cid, title, credits]) => ({ id: cid, title, credits }));

async function open(search: string, opts: ApiOpts = {}) {
  window.history.replaceState(null, "", "/" + search);
  const api = mockApi({ majors: FOUR, ...opts });
  const user = userEvent.setup();
  render(<App />);
  await settle();
  await settle();
  return { api, user };
}

async function flush() {
  await act(async () => {
    for (let i = 0; i < 4; i++) await new Promise((r) => setTimeout(r, 0));
  });
}

async function openPlan(id: Id, opts: ApiOpts = {}) {
  const ctx = await open(`?major=${id}`, opts);
  await ctx.user.click(within(screen.getByRole("navigation")).getByRole("button", { name: "Plan" }));
  return ctx;
}

async function build(user: User) {
  await user.click(ui.build());
  await flush();
}

const select = (name: string) => selectIn(name)!; // redesign, section 5

// ---------- AC-20 ----------

describe("AC-20 four majors", () => {
  it("AC-20 the first page shows four buttons, in order", async () => {
    await open("");
    await screen.findByRole("heading", { name: "What's your major?" });
    expect(screen.getAllByRole("button").map((b) => norm(b))).toEqual([
      "Computer Science",
      "Economics",
      "Human Centered Design & Engineering",
      "Physics",
    ]);
  });

  it.each([ECON, PHYSICS])("AC-20 ?major=$id opens directly", async (major) => {
    await open(`?major=${major.id}`);
    expect(screen.queryByRole("heading", { name: "What's your major?" })).toBeNull();
    expect(select("Major")).toHaveValue(major.id);
    expect(
      screen.getByRole("heading", { name: `Ask about your ${major.short} degree` }),
    ).toBeInTheDocument();
    for (const e of major.examples) expect(screen.getByRole("button", { name: e })).toBeEnabled();
    const options = within(select("Major")).getAllByRole("option");
    expect(options.map((o) => norm(o))).toEqual(["CS", "Economics", "HCDE", "Physics"]);
  });

  it.each([ECON, PHYSICS])("AC-20 the $title button opens that major", async (major) => {
    const { user } = await open("");
    await user.click(await screen.findByRole("button", { name: major.title }));
    await flush();
    expect(select("Major")).toHaveValue(major.id);
    expect(new URLSearchParams(window.location.search).get("major")).toBe(major.id);
  });
});

// ---------- AC-21 ----------

describe("AC-21 the Plan tab of a new major", () => {
  it.each([ECON, PHYSICS])("AC-21 $id shows both questions with their defaults", async (major) => {
    await openPlan(major.id as Id);
    const math = select(MATH_Q);
    expect(math).toHaveValue("MATH 124");
    const texts = within(math).getAllByRole("option").map((o) => norm(o));
    expect(texts).toEqual(["MATH 120: Precalculus", "MATH 124: Calculus"]);
    const admission = select(major.admission && (major.admission as any).question);
    expect(admission).toHaveValue((major.admission as any).default);
    expect(within(admission).getAllByRole("option").map((o) => norm(o))).toEqual(
      (major.admission as any).options.map((o: any) => o.label),
    );
  });

  it.each([
    ["econ", "admitted", "MATH 120"],
    ["econ", "other", "MATH 124"],
    ["physics", "early", "MATH 120"],
    ["physics", "standard", "MATH 124"],
    ["physics", "admitted", "MATH 124"],
  ] as const)("AC-21 %s sends %s and %s", async (id, path, start) => {
    const major = id === "econ" ? ECON : PHYSICS;
    const { api, user } = await openPlan(id, { plan: () => okJson(feasible(planOf(id))) });
    await user.selectOptions(select((major.admission as any).question), path);
    await user.selectOptions(select(MATH_Q), start);
    await build(user);
    const body = api.bodies()[0];
    expect(body.major).toBe(id);
    expect(body.admission).toBe(path);
    expect(body.starting_points).toEqual({ math: start });
  });

  it.each(["econ", "physics"] as const)(
    "AC-21 %s shows the plan with course names, credits and slots",
    async (id) => {
      const { user } = await openPlan(id, {
        courses: courseList(id),
        plan: () => okJson(feasible(planOf(id))),
      });
      await build(user);
      const rows = within(ui.results()).getAllByRole("row").slice(1);
      expect(rows).toHaveLength(2);
      const cells = rows.map((r) => Array.from(r.querySelectorAll("td,th")) as HTMLElement[]);
      const ids = PLANS[id].courses.map((c) => c[0]);
      for (const [i, pair] of [ids.slice(0, 2), ids.slice(2)].entries()) {
        for (const cid of pair) {
          // redesign, section 9: id and title
          const title = PLANS[id].courses.find((c) => c[0] === cid)![1];
          expect(
            within(cells[i][1]).getByRole("button", { name: `${cid} ${title}` }),
          ).toBeInTheDocument();
        }
      }
      expect(norm(cells[0][2])).toContain("Social Sciences");
      expect(norm(cells[1][2])).toContain("Free elective");
      expect(norm(cells[0][3])).toBe("15");
      expect(norm(cells[1][3])).toBe("11");
      expect(norm(ui.results())).toContain("26 credits planned over 2 quarters");
    },
  );
});

describe("AC-21 the course search box of a new major", () => {
  it.each(["econ", "physics"] as const)(
    "AC-21 %s: the placeholder uses its starting point's default, MATH 124",
    async (id) => {
      await openPlan(id, { courses: courseList(id) });
      openGroup("What you've finished");
      const box = screen.getByRole("combobox", { name: "Courses already taken" });
      const placeholder = box.getAttribute("placeholder") ?? "";
      expect(placeholder).toContain("MATH 124");
      expect(placeholder).not.toContain("CSE");
    },
  );
});

// ---------- AC-22 ----------

describe("AC-22 course details", () => {
  it.each(["econ", "physics"] as const)(
    "AC-22 every course of a %s plan opens its details",
    async (id) => {
      const info = new Map<string, readonly [string, string, number]>(
        PLANS[id].courses.map((c) => [c[0], c]),
      );
      for (const [cid, title, credits] of PLANS[id].courses) {
        const { user } = await openPlan(id, {
          courses: courseList(id),
          plan: () => okJson(feasible(planOf(id))),
          details: (wanted) => {
            const [c, t, n] = info.get(wanted)!;
            return okJson({
              id: c, title: t, credits: n, prereqs: [["MATH 120"]], offered: ["AU", "SP"],
              gen_ed: [], unlocks: [], recommended: [],
            });
          },
        });
        await build(user);
        await user.click(classButton(cid));
        const dialog = await screen.findByRole("region", { name: `${cid} ${title}` });
        const text = norm(dialog);
        expect(text).toContain(`${credits} credit`);
        expect(text).toContain("Prerequisites: MATH 120");
        expect(text).toContain("Offered: Autumn, Spring");
        const { cleanup } = await import("@testing-library/react");
        cleanup();
      }
    },
  );
});

// ---------- AC-23 ----------

const LANGUAGE =
  "Your degree also needs a foreign language: up to 15 credits, or none if you took enough in high school. This plan doesn't include it. You can use elective slots for it.";
const draft = (short: string) =>
  `${short} plans are a draft. No ${short} adviser has checked them yet, so confirm yours with one.`;

describe("AC-23 notes", () => {
  async function notes(id: Id, extra: object = {}, majors: unknown[] = FOUR) {
    const { user } = await openPlan(id, {
      majors,
      plan: () => okJson(feasible(planOf("econ", extra))),
    });
    await build(user);
    expect(screen.getByRole("heading", { level: 2, name: "Your plan" })).toBeInTheDocument();
    return norm(ui.results());
  }
  const count = (text: string, part: string) => text.split(part).length - 1;

  it.each([
    ["cs", true, null],
    ["econ", true, "Economics"],
    ["hcde", false, null],
    ["physics", true, "Physics"],
  ] as [Id, boolean, string | null][])(
    "AC-23 %s: the language note and the draft note",
    async (id, language, draftOf) => {
      const t = await notes(id);
      expect(count(t, LANGUAGE)).toBe(language ? 1 : 0);
      if (!language) expect(t).not.toContain("foreign language");
      if (id === "hcde") expect(count(t, draft("HCDE"))).toBe(1);
      else if (draftOf) expect(count(t, draft(draftOf))).toBe(1);
      else expect(t).not.toContain("plans are a draft");
    },
  );

  // redesign, section 9: draft, admission, language; suggestions are in "More about this plan"
  it("AC-23 the notes are in the new order, the language note outside the table", async () => {
    const t = await notes("econ", {
      suggested: ["MATH 124", "ECON 382"],
      admission: { path: "other", assumed: false, opens: "WI2028" },
    });
    const at = [
      draft("Economics"),
      "This plan assumes you're admitted for Winter 2028. That's the earliest possible, and it isn't guaranteed.",
      LANGUAGE,
      "These courses are suggestions, and others count too: MATH 124, ECON 382.",
    ].map((s) => t.indexOf(s));
    expect(at.every((n) => n >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    const note = within(ui.results()).getByText(LANGUAGE);
    const table = within(ui.results()).getByRole("table");
    expect(table.contains(note)).toBe(false);
  });

  it.each([
    ["null", { ...ECON, foreign_language: null }],
    ["missing", (({ foreign_language: _, ...rest }) => rest)(ECON)],
  ])("AC-23 no language note when the major's foreign_language is %s", async (_n, econ) => {
    const t = await notes("econ", {}, [CS_MAJOR, econ, HCDE_MAJOR, PHYSICS]);
    expect(t).not.toContain("foreign language");
  });
});
