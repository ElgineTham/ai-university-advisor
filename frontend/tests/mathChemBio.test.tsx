/**
 * specs/math-chem-bio.md, website: the website part of AC-14 and AC-23 (section 2). AC ids in test
 * names are from that spec. The API is mocked; entries follow section 2 (`sequences`) and 4. AC-27
 * covers the select's first entry `Choose for me`.
 */
import { act, cleanup, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../src/App";
import { CS_AREAS, CS_MAJOR, HCDE_MAJOR, INFEASIBLE, feasible } from "./fixtures";
import {
  classButton, mockApi, norm, okJson, posted, readBlob, screen, selectIn, setNum, settle, ui,
  within, type ApiOpts, type User,
} from "./helpers";

const MATH_POINT = {
  id: "math",
  question: "Where are you starting in math?",
  default: "MATH 124",
  options: [
    { course: "MATH 120", label: "Precalculus" },
    { course: "MATH 124", label: "Calculus" },
  ],
};
const CHEM_POINT = {
  id: "chemistry",
  question: "Where are you starting in chemistry?",
  default: "CHEM 142",
  options: [
    { course: "CHEM 110", label: "Preparation for general chemistry" },
    { course: "CHEM 142", label: "General chemistry" },
  ],
};
const SEQUENCE = {
  id: "chemistry",
  question: "Which chemistry sequence do you want?",
  choices: [
    { id: "full", label: "Full organic series: 6 courses, keeps most options open" },
    { id: "middle", label: "Shorter organic series: CHEM 223 and 224" },
    { id: "short", label: "Short series: CHEM 120, 220 and 221" },
  ],
};
const HELP =
  "The plan continues a sequence you've already started, or uses the first one in this list.";
const OLD_HELP = "If you've already started another sequence, the plan continues that one.";
const AUTO = "Choose for me";

type Id = "biology" | "chemistry" | "cs" | "econ" | "hcde" | "math" | "physics";
type NewId = "biology" | "chemistry" | "math";

const newMajor = (id: string, short: string, points: unknown[], options: [string, string][],
                  sequences: unknown[] = []) => ({
  id,
  short,
  title: short,
  draft: true,
  examples: [`${short} plan example`, `${short} prerequisite example`, `${short} admission example`],
  advising: { label: `Contact ${short} advising`, url: `https://example.edu/${id}` },
  starting_points: points,
  admission: {
    question: `Are you already admitted to the ${short} major?`,
    default: options[1][0],
    options: options.map(([oid, label]) => ({ id: oid, label })),
  },
  areas: CS_AREAS,
  foreign_language: 15 as number | null,
  sequences,
});

const BIOLOGY = newMajor("biology", "Biology", [MATH_POINT, CHEM_POINT],
  [["admitted", "Yes"], ["other", "Not yet"]], [SEQUENCE]);
const CHEMISTRY = newMajor("chemistry", "Chemistry", [MATH_POINT, CHEM_POINT],
  [["admitted", "Yes"], ["other", "Not yet"]]);
const MATH = newMajor("math", "Mathematics", [MATH_POINT], [
  ["admitted", "Yes"], ["standard", "Not yet"],
  ["early", "Not yet, declaring early (grades of 3.8 or higher)"],
]);
const NEW = { biology: BIOLOGY, chemistry: CHEMISTRY, math: MATH };
const SEVEN = [
  BIOLOGY,
  CHEMISTRY,
  { ...CS_MAJOR, foreign_language: 15, sequences: [] },
  { ...newMajor("econ", "Economics", [MATH_POINT], [["admitted", "Yes"], ["other", "Not yet"]]) },
  { ...HCDE_MAJOR, foreign_language: null, sequences: [] },
  MATH,
  { ...newMajor("physics", "Physics", [MATH_POINT], [["admitted", "Yes"], ["standard", "Not yet"]]) },
];

const COURSES: Record<NewId, [string, string, number][]> = {
  biology: [
    ["BIOL 180", "Introductory Biology", 5],
    ["CHEM 142", "General Chemistry", 5],
    ["BIOL 200", "Introductory Biology 2", 5],
    ["Q SCI 381", "Introduction to Probability and Statistics", 5],
  ],
  chemistry: [
    ["CHEM 142", "General Chemistry", 5],
    ["MATH 124", "Calculus with Analytic Geometry I", 5],
    ["CHEM 455", "Physical Chemistry", 3],
    ["AMATH 351", "Differential Equations", 3],
  ],
  math: [
    ["MATH 124", "Calculus with Analytic Geometry I", 5],
    ["MATH 125", "Calculus with Analytic Geometry II", 5],
    ["MATH 327", "Introductory Real Analysis I", 3],
    ["MATH 407", "Linear Optimization", 3],
  ],
};
const courseList = (id: NewId) =>
  COURSES[id].map(([cid, title, credits]) => ({ id: cid, title, credits }));
const planOf = (id: NewId) => {
  const c = COURSES[id];
  return {
    degree_name: id,
    quarters: [
      { term: "AU2026", courses: [c[0][0], c[1][0]], slots: ["SSc"], credits: 15 },
      { term: "WI2027", courses: [c[2][0], c[3][0]], slots: ["ELECTIVE"], credits: 11 },
    ],
    ignored_completed: [] as string[],
    total_credits: 26,
  };
};
const chosen = (choice: string, label: string, assumed: boolean) => [
  { id: "chemistry", choice, option: `${choice}-regular`, label, assumed },
];
const bioReply = (choice = "full", label = "Full series with general chemistry", assumed = true) =>
  okJson({ ...feasible(planOf("biology")), sequences: chosen(choice, label, assumed) });
/** Answers as the server would for what was sent. */
const bioServer = (body: any) => {
  const choice = body.sequences?.chemistry ?? "full";
  return bioReply(choice, `Label of ${choice}`, !body.sequences?.chemistry);
};

async function open(search: string, opts: ApiOpts = {}) {
  window.history.replaceState(null, "", "/" + search);
  const api = mockApi({ majors: SEVEN, ...opts });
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

const toPlan = (user: User) =>
  user.click(within(screen.getByRole("navigation")).getByRole("button", { name: "Plan" }));

async function openPlan(id: Id, opts: ApiOpts = {}) {
  const ctx = await open(`?major=${id}`, opts);
  await toPlan(ctx.user);
  return ctx;
}

async function build(user: User) {
  await user.click(ui.build());
  await flush();
}

async function switchTo(user: User, id: Id) {
  await user.selectOptions(screen.getByRole("combobox", { name: "Major" }), id);
  await flush();
  const dialog = screen.queryByRole("dialog") ?? screen.queryByRole("alertdialog");
  if (dialog) {
    await user.click(within(dialog).getByRole("button", { name: "Switch" }));
    await flush();
  }
}

// redesign, section 5: the selects are in groups
const select = (name: string) => selectIn(name)!;
const maybe = (name: string) => selectIn(name);
const optionTexts = (el: HTMLElement) => within(el).getAllByRole("option").map((o) => norm(o));
const follows = (a: Element, b: Element) =>
  Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
const sequenceSelect = () => select(SEQUENCE.question);
const form = () => screen.getByRole("form", { name: "Plan settings" });

// ---------- AC-23 seven majors ----------

describe("AC-23 seven majors", () => {
  it("AC-23 the first page shows seven buttons, in order", async () => {
    await open("");
    await screen.findByRole("heading", { name: "What's your major?" });
    expect(screen.getAllByRole("button").map((b) => norm(b))).toEqual([
      "Biology",
      "Chemistry",
      "Computer Science",
      "Economics",
      "Human Centered Design & Engineering",
      "Mathematics",
      "Physics",
    ]);
  });

  it.each(["biology", "chemistry", "math"] as NewId[])(
    "AC-23 ?major=%s opens directly, with its examples and all seven in the dropdown",
    async (id) => {
      const major = NEW[id];
      await open(`?major=${id}`);
      expect(screen.queryByRole("heading", { name: "What's your major?" })).toBeNull();
      expect(select("Major")).toHaveValue(id);
      expect(
        screen.getByRole("heading", { name: `Ask about your ${major.short} degree` }),
      ).toBeInTheDocument();
      for (const e of major.examples) expect(screen.getByRole("button", { name: e })).toBeEnabled();
      expect(optionTexts(select("Major"))).toEqual(
        ["Biology", "Chemistry", "CS", "Economics", "HCDE", "Mathematics", "Physics"]);
    },
  );

  it.each(["biology", "chemistry", "math"] as NewId[])(
    "AC-23 the %s button opens that major",
    async (id) => {
      const { user } = await open("");
      await user.click(await screen.findByRole("button", { name: NEW[id].title }));
      await flush();
      expect(select("Major")).toHaveValue(id);
      expect(new URLSearchParams(window.location.search).get("major")).toBe(id);
    },
  );

  it.each(["biology", "chemistry", "math"] as NewId[])(
    "AC-23 %s shows its starting questions and admission question with their defaults",
    async (id) => {
      const major = NEW[id];
      await openPlan(id);
      expect(optionTexts(select(MATH_POINT.question))).toEqual(
        ["MATH 120: Precalculus", "MATH 124: Calculus"]);
      expect(select(MATH_POINT.question)).toHaveValue("MATH 124");
      if (id === "math") expect(maybe(CHEM_POINT.question)).toBeNull();
      else {
        expect(select(CHEM_POINT.question)).toHaveValue("CHEM 142");
        expect(optionTexts(select(CHEM_POINT.question))).toEqual(
          ["CHEM 110: Preparation for general chemistry", "CHEM 142: General chemistry"]);
        expect(follows(select(MATH_POINT.question), select(CHEM_POINT.question))).toBe(true);
      }
      const admission = select(major.admission.question);
      expect(admission).toHaveValue(major.admission.default);
      expect(optionTexts(admission)).toEqual(major.admission.options.map((o) => o.label));
    },
  );

  it.each([
    ["biology", "other", { math: "MATH 120", chemistry: "CHEM 110" }],
    ["chemistry", "admitted", { math: "MATH 124", chemistry: "CHEM 110" }],
    ["chemistry", "other", { math: "MATH 120", chemistry: "CHEM 142" }],
    ["math", "early", { math: "MATH 120" }],
    ["math", "standard", { math: "MATH 124" }],
  ] as [NewId, string, Record<string, string>][])(
    "AC-23 %s sends the path %s and the starting courses",
    async (id, path, points) => {
      const { api, user } = await openPlan(id, { plan: () => okJson(feasible(planOf(id))) });
      await user.selectOptions(select(NEW[id].admission.question), path);
      await user.selectOptions(select(MATH_POINT.question), points.math);
      if (points.chemistry)
        await user.selectOptions(select(CHEM_POINT.question), points.chemistry);
      await build(user);
      const body = api.bodies()[0];
      expect(body.major).toBe(id);
      expect(body.admission).toBe(path);
      expect(body.starting_points).toEqual(points);
      expect("sequences" in body).toBe(false);
    },
  );

  it.each(["biology", "chemistry", "math"] as NewId[])(
    "AC-23 %s shows the plan and every course opens its details",
    async (id) => {
      for (const [cid, title, credits] of COURSES[id]) {
        const { user } = await openPlan(id, {
          courses: courseList(id),
          plan: () => okJson(feasible(planOf(id))),
          details: (wanted) => {
            const [c, t, n] = COURSES[id].find((x) => x[0] === wanted)!;
            return okJson({
              id: c, title: t, credits: n, prereqs: [["MATH 120"]], offered: ["AU", "SP"],
              gen_ed: [], unlocks: [], recommended: [],
            });
          },
        });
        await build(user);
        expect(within(ui.results()).getAllByRole("row")).toHaveLength(3);
        expect(norm(ui.results())).toContain("26 credits planned over 2 quarters");
        await user.click(classButton(cid));
        const dialog = await screen.findByRole("region", { name: `${cid} ${title}` });
        expect(norm(dialog)).toContain(`${credits} credit`);
        expect(norm(dialog)).toContain("Prerequisites: MATH 120");
        expect(norm(dialog)).toContain("Offered: Autumn, Spring");
        cleanup();
      }
    },
  );

  it.each(["biology", "chemistry", "math"] as NewId[])(
    "AC-23 %s: the language note and the draft note",
    async (id) => {
      const { user } = await openPlan(id, {
        plan: () => okJson(feasible(planOf(id))),
      });
      await build(user);
      const text = norm(ui.results());
      const short = NEW[id].short;
      const language =
        "Your degree also needs a foreign language: up to 15 credits, or none if you took " +
        "enough in high school. This plan doesn't include it. You can use elective slots for it.";
      const draft =
        `${short} plans are a draft. No ${short} adviser has checked them yet, ` +
        "so confirm yours with one.";
      expect(text.split(language)).toHaveLength(2);
      expect(text.split(draft)).toHaveLength(2);
    },
  );

  it.each(["biology", "chemistry", "math"] as NewId[])(
    "AC-23 %s: the CSV has the plan",
    async (id) => {
      const create = vi.fn((_b: Blob) => "blob:mock-url");
      (URL as any).createObjectURL = create;
      (URL as any).revokeObjectURL = vi.fn();
      vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
      try {
        const { user } = await openPlan(id, { plan: () => okJson(feasible(planOf(id))) });
        await build(user);
        await user.click(screen.getByRole("button", { name: "Download CSV" }));
        const c = COURSES[id];
        expect(await readBlob(create.mock.calls.at(-1)![0])).toBe(
          [
            "Quarter,Courses,Gen-ed and electives,Credits",
            `Autumn 2026,${c[0][0]}; ${c[1][0]},Social Sciences,15`,
            `Winter 2027,${c[2][0]}; ${c[3][0]},Free elective,11`,
            "Total,,,26",
          ].join("\n"),
        );
      } finally {
        delete (URL as any).createObjectURL;
        delete (URL as any).revokeObjectURL;
      }
    },
  );
});

// ---------- AC-14 the sequence select ----------

describe("AC-14 the question about the sequence", () => {
  it("AC-27 'Choose for me' first and selected, then every choice in order, and the help text", async () => {
    await openPlan("biology");
    const el = sequenceSelect();
    expect(el.tagName).toBe("SELECT");
    expect(optionTexts(el)).toEqual([AUTO, ...SEQUENCE.choices.map((c) => c.label)]);
    expect(el).toHaveDisplayValue(AUTO);
    expect(form()).toContainElement(el);
    const help = within(form()).getByText(HELP);
    expect(follows(el, help)).toBe(true);
    expect(follows(help, ui.build())).toBe(true);
    expect(norm(form())).not.toContain(OLD_HELP);
  });

  it("AC-14 comes after the starting questions", async () => {
    await openPlan("biology");
    expect(follows(select(MATH_POINT.question), sequenceSelect())).toBe(true);
    expect(follows(select(CHEM_POINT.question), sequenceSelect())).toBe(true);
  });

  it.each(["chemistry", "math", "cs", "econ", "hcde", "physics"] as Id[])(
    "AC-14 %s has no question, no help text and sends no sequences",
    async (id) => {
      const { api, user } = await openPlan(id, { plan: () => okJson(INFEASIBLE) });
      expect(maybe(SEQUENCE.question)).toBeNull();
      expect(norm(form())).not.toContain(HELP);
      await build(user);
      // redesign, section 8: the first request and the search from 16 to 20
      await screen.findByText("It doesn't fit with 20 credits per quarter either.");
      expect(api.bodies()).toHaveLength(6);
      for (const body of api.bodies()) expect("sequences" in body).toBe(false);
    },
  );

  it("AC-14 a major whose entry has no `sequences` field still works", async () => {
    const { sequences: _, ...bare } = CHEMISTRY;
    const { api, user } = await openPlan("chemistry", {
      majors: [bare],
      plan: () => okJson(feasible(planOf("chemistry"))),
    });
    await build(user);
    expect("sequences" in api.bodies()[0]).toBe(false);
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it("AC-27 'Choose for me' sends no sequences field", async () => {
    const { api, user } = await openPlan("biology", { plan: bioServer });
    await build(user);
    expect(api.bodies()[0].major).toBe("biology");
    expect("sequences" in api.bodies()[0]).toBe(false);
  });

  it.each(["full", "middle", "short"])(
    "AC-27 %s is sent, also when it is the first, and the help text goes",
    async (choice) => {
      const { api, user } = await openPlan("biology", { plan: bioServer });
      await user.selectOptions(sequenceSelect(), choice);
      expect(norm(form())).not.toContain(HELP);
      expect(norm(form())).not.toContain(OLD_HELP);
      await build(user);
      expect(api.bodies()[0].sequences).toEqual({ chemistry: choice });
    },
  );

  it.each(["full", "short"])(
    "AC-27 going back from %s to 'Choose for me' stops sending the field and shows the text",
    async (choice) => {
      const { api, user } = await openPlan("biology", { plan: bioServer });
      await user.selectOptions(sequenceSelect(), choice);
      await build(user);
      await user.selectOptions(sequenceSelect(), AUTO);
      expect(within(form()).getByText(HELP)).toBeInTheDocument();
      await posted(api, 2); // redesign, section 6: sent by itself
      expect(api.bodies()[1].major).toBe("biology");
      expect("sequences" in api.bodies()[1]).toBe(false);
    },
  );

  // redesign, section 8: the raise button is gone; the slider and the search take its place
  it.each(
    ["Graduate one quarter later", "the slider"].flatMap((how) =>
      [AUTO, "full", "middle", "short"].map((choice) => [how, choice])),
  )("AC-27 '%s' keeps the choice %s", async (how, choice) => {
    const { api, user } = await openPlan("biology", {
      // redesign, section 8: nothing up to 20 fits, so the usual view with its button appears
      plan: (body, i) => (i < 6 ? okJson(INFEASIBLE) : bioServer(body)),
    });
    await user.selectOptions(sequenceSelect(), choice);
    await user.click(ui.build());
    await screen.findByText("It doesn't fit with 20 credits per quarter either.");
    if (how === "the slider") setNum(ui.maxCredits(), 18);
    else await user.click(screen.getByRole("button", { name: how }));
    await posted(api, 7);
    for (const body of api.bodies()) {
      if (choice === AUTO) expect("sequences" in body).toBe(false);
      else expect(body.sequences).toEqual({ chemistry: choice });
    }
    if (choice === AUTO) expect(sequenceSelect()).toHaveDisplayValue(AUTO);
    else expect(sequenceSelect()).toHaveValue(choice);
  });

  it("AC-14 one select per question, each sent under its own id", async () => {
    const other = {
      id: "physics",
      question: "Which physics sequence do you want?",
      choices: [{ id: "a", label: "Algebra" }, { id: "b", label: "Calculus" }],
    };
    const { api, user } = await openPlan("biology", {
      majors: [{ ...BIOLOGY, sequences: [SEQUENCE, other] }],
      plan: bioServer,
    });
    expect(follows(sequenceSelect(), select(other.question))).toBe(true);
    expect(optionTexts(select(other.question))).toEqual([AUTO, "Algebra", "Calculus"]);
    expect(select(other.question)).toHaveDisplayValue(AUTO);
    await user.selectOptions(select(other.question), "b");
    await build(user);
    expect(api.bodies()[0].sequences).toEqual({ physics: "b" });
    await user.selectOptions(sequenceSelect(), "middle");
    await posted(api, 2);
    expect(api.bodies()[1].sequences).toEqual({ chemistry: "middle", physics: "b" });
    await user.selectOptions(select(other.question), "a");
    await posted(api, 3);
    expect(api.bodies()[2].sequences).toEqual({ chemistry: "middle", physics: "a" });
  });
});

// ---------- AC-14 the line with a plan ----------

describe("AC-14 the line that names the sequence", () => {
  const count = (text: string, part: string) => text.split(part).length - 1;

  it.each([
    ["full", "Full series with general chemistry", true],
    ["short", "Short series: CHEM 120, 220 and 221", false],
    ["middle", "Middle series after the accelerated courses", true],
  ] as [string, string, boolean][])(
    "AC-14 with a plan (%s) the label of the answer is shown once",
    async (choice, label, assumed) => {
      const { user } = await openPlan("biology", { plan: () => bioReply(choice, label, assumed) });
      await build(user);
      expect(count(norm(ui.results()), `Chemistry sequence: ${label.replace(/\.$/, "")}.`)).toBe(1);
      expect(screen.getByRole("table")).toBeInTheDocument();
    },
  );

  it("AC-14 the line follows the latest answer", async () => {
    const { api, user } = await openPlan("biology", { plan: bioServer });
    await build(user);
    expect(norm(ui.results())).toContain("Chemistry sequence: Label of full.");
    await user.selectOptions(sequenceSelect(), "short");
    await posted(api, 2);
    expect(norm(ui.results())).toContain("Chemistry sequence: Label of short.");
    expect(norm(ui.results())).not.toContain("Label of full");
  });

  it.each(["chemistry", "math"] as NewId[])(
    "AC-14 %s: no such line when the answer has no sequences",
    async (id) => {
      const { user } = await openPlan(id, { plan: () => okJson(feasible(planOf(id))) });
      await build(user);
      expect(screen.getByRole("table")).toBeInTheDocument();
      expect(norm(ui.results())).not.toMatch(/ sequence:/);
    },
  );
});

// ---------- AC-14 switching majors clears it ----------

describe("AC-14 switching majors clears the choice", () => {
  it.each(["chemistry", "cs"] as Id[])(
    "AC-14 biology to %s: no question, and the field is not carried over",
    async (to) => {
      const { api, user } = await openPlan("biology", { plan: bioServer });
      await user.selectOptions(sequenceSelect(), "short");
      await build(user);
      await switchTo(user, to);
      await toPlan(user);
      expect(maybe(SEQUENCE.question)).toBeNull();
      expect(document.body.textContent).not.toContain("Chemistry sequence:");
      expect(document.body.textContent).not.toContain(HELP);
      await build(user);
      const last = api.bodies().at(-1);
      expect(last.major).toBe(to);
      expect("sequences" in last).toBe(false);
    },
  );

  it.each(["full", "short"])("AC-27 back to biology after %s: 'Choose for me', nothing sent", async (was) => {
    const { api, user } = await openPlan("biology", { plan: bioServer });
    await user.selectOptions(sequenceSelect(), was);
    await build(user);
    await switchTo(user, "math");
    await switchTo(user, "biology");
    await toPlan(user);
    expect(sequenceSelect()).toHaveDisplayValue(AUTO);
    expect(within(form()).getByText(HELP)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("Chemistry sequence:");
    await build(user);
    expect("sequences" in api.bodies().at(-1)).toBe(false);
  });

  it("AC-14 switching without having planned clears it too", async () => {
    const { user } = await openPlan("biology");
    await user.selectOptions(sequenceSelect(), "middle");
    await switchTo(user, "chemistry");
    await switchTo(user, "biology");
    await toPlan(user);
    expect(sequenceSelect()).toHaveDisplayValue(AUTO);
  });
});
