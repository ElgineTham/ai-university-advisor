/** specs/website-redesign.md, section 5: AC-4, AC-5, AC-19. */
import { describe, expect, it } from "vitest";
import { AREA_CODES, AREA_LABELS, HCDE_MAJOR } from "./fixtures";
import {
  GROUPS, fireEvent, groupButton, norm, openGroup, screen, setNum, ui, within, type Group,
} from "./helpers";
import {
  BASIC, BIO, BIO_ADMISSION, CHEM_POINT, MATH_POINT, SEQUENCE, UPDATES, build, button,
  defaultBody, fake, invalid, maybeButton, noFit, okPlan, pickCourse, rejected, select, setSlider,
  setValue, slider, start, tick, type Id, itSendsAt400,
} from "./redesign";

const form = () => screen.getByRole("form", { name: "Plan settings" });
const expanded = () =>
  GROUPS.filter((g) => groupButton(g)?.getAttribute("aria-expanded") === "true");
const present = () => GROUPS.filter((g) => groupButton(g));
const toggle = (g: Group) => fireEvent.click(groupButton(g)!);
const follows = (a: Element, b: Element) =>
  Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
const headingOf = (g: Group) => {
  const h = groupButton(g)!.closest("h1,h2,h3,h4,h5,h6,[role=heading]");
  expect(h, `the button of "${g}" is in a heading`).not.toBeNull();
  return h as HTMLElement;
};
/** The elements of the form whose whole text is `text`. */
const saying = (text: string) =>
  Array.from(form().querySelectorAll("*")).filter(
    (e) => !/^(OPTION|SELECT)$/.test(e.tagName) && norm(e) === text,
  );
/** The closed group `g` shows exactly `text` as its summary. */
function summary(g: Group, text: string) {
  const all = saying(text);
  expect(all.length, `a summary "${text}" for ${g} in: ${norm(form())}`).toBeGreaterThan(0);
  const el = all[0];
  expect(el.closest("[hidden]")).toBeNull();
  const heading = headingOf(g);
  expect(heading.contains(el) || follows(heading, el)).toBe(true);
  const next = GROUPS.slice(GROUPS.indexOf(g) + 1).find((n) => groupButton(n));
  if (next) expect(follows(el, headingOf(next))).toBe(true);
}
/** Close whichever group is open, so that all show their summaries. */
function closeAll() {
  for (const g of expanded()) toggle(g);
  expect(expanded()).toEqual([]);
}
const bio = (opts = {}) => start({ search: "?major=biology", ...opts });
/** The value of the entry "Choose for me". */
const chooseForMe = () => {
  const el = select(SEQUENCE.question);
  setValue(el, el.options[0].value);
};

const FIELDS: Record<Group, [string, string][]> = {
  When: [
    ["combobox", "Start quarter"], ["combobox", "Start year"],
    ["combobox", "Graduate by quarter"], ["combobox", "Graduate by year"],
    ["combobox", BIO_ADMISSION.question],
  ],
  "What you've finished": [
    ["combobox", "Courses already taken"],
    ["spinbutton", "Credits already earned elsewhere"], ["button", "Advanced"],
  ],
  "Where you start": [
    ["combobox", MATH_POINT.question], ["combobox", CHEM_POINT.question],
    ["combobox", SEQUENCE.question],
  ],
};

itSendsAt400();

describe("AC-4 the groups", () => {
  it("AC-4 three groups, each a heading with a button, in order, the first open", async () => {
    await bio();
    expect(present()).toEqual([...GROUPS]);
    expect(follows(headingOf("When"), headingOf("What you've finished"))).toBe(true);
    expect(follows(headingOf("What you've finished"), headingOf("Where you start"))).toBe(true);
    for (const g of GROUPS) {
      expect(groupButton(g)).toHaveAttribute("aria-expanded", g === "When" ? "true" : "false");
    }
  });

  it.each(GROUPS)("AC-4 with %s open, its fields are shown and no others", async (open) => {
    await bio();
    openGroup(open);
    expect(expanded()).toEqual([open]);
    for (const g of GROUPS) {
      for (const [role, name] of FIELDS[g]) {
        const found = screen.queryByRole(role, { name });
        if (g === open) expect(found, name).not.toBeNull();
        else expect(found, name).toBeNull();
      }
    }
  });

  it("AC-4 at most one group is open, and the open one can be closed", async () => {
    await bio();
    toggle("Where you start");
    expect(expanded()).toEqual(["Where you start"]);
    toggle("What you've finished");
    expect(expanded()).toEqual(["What you've finished"]);
    toggle("What you've finished");
    expect(expanded()).toEqual([]);
    toggle("When");
    expect(expanded()).toEqual(["When"]);
  });

  it("AC-4 the slider, summer and Build plan are outside the groups and always there", async () => {
    await bio();
    for (const open of [...GROUPS, null]) {
      if (open) openGroup(open);
      else closeAll();
      expect(slider()).toBeInTheDocument();
      expect(ui.summer()).toBeInTheDocument();
      expect(ui.build()).toBeEnabled();
      expect(follows(headingOf("Where you start"), slider())).toBe(true);
    }
  });

  it("AC-4 Next opens the next group and moves focus to its heading", async () => {
    await bio();
    const next = () => screen.queryAllByRole("button", { name: /^Next:/ });
    const focusOn = (g: Group) => {
      const h = headingOf(g);
      expect(document.activeElement === h || h.contains(document.activeElement)).toBe(true);
    };
    expect(next().map((b) => norm(b))).toEqual(["Next: What you've finished"]);
    fireEvent.click(next()[0]);
    expect(expanded()).toEqual(["What you've finished"]);
    focusOn("What you've finished");
    expect(next().map((b) => norm(b))).toEqual(["Next: Where you start"]);
    fireEvent.click(next()[0]);
    expect(expanded()).toEqual(["Where you start"]);
    focusOn("Where you start");
    expect(next()).toHaveLength(0);
  });

  it("AC-4 Next sends nothing", async () => {
    const { api } = await bio();
    fireEvent.click(button("Next: What you've finished"));
    fireEvent.click(button("Next: Where you start"));
    expect(api.posts()).toHaveLength(0);
  });

  it("AC-4 CS has no admission question, and all three groups", async () => {
    await start();
    expect(present()).toEqual([...GROUPS]);
    openGroup("When");
    expect(screen.queryByRole("combobox", { name: /admitted/ })).toBeNull();
    openGroup("Where you start");
    expect(
      screen.getByRole("combobox", { name: "Where are you starting in programming?" }),
    ).toBeInTheDocument();
  });

  it("AC-4 HCDE has no third group, and no Next on the second", async () => {
    await start({ search: "?major=hcde" });
    expect(present()).toEqual(["When", "What you've finished"]);
    expect(screen.queryByText("Where you start")).toBeNull();
    openGroup("When");
    expect(
      screen.getByRole("combobox", { name: HCDE_MAJOR.admission.question }),
    ).toBeInTheDocument();
    fireEvent.click(button("Next: What you've finished"));
    expect(screen.queryByRole("button", { name: /^Next:/ })).toBeNull();
  });

  it("AC-4 a major with a sequence question but no starting question has the third group", async () => {
    await bio({ majors: [{ ...BIO, starting_points: [] }] });
    expect(present()).toEqual([...GROUPS]);
    openGroup("Where you start");
    expect(screen.getByRole("combobox", { name: SEQUENCE.question })).toBeInTheDocument();
  });

  it("AC-4 help texts of the fields stay", async () => {
    await bio();
    openGroup("Where you start");
    expect(norm(form())).toContain("Courses you've already taken are skipped.");
    expect(norm(form())).toContain(
      "The plan continues a sequence you've already started, or uses the first one in this list.",
    );
    openGroup("What you've finished");
    expect(norm(form())).toMatch(/transfer/i);
  });

  it("AC-4 opening and closing groups keeps the values", async () => {
    await bio();
    setValue(ui.startQ(), "WI");
    setNum(ui.total(), 30);
    setValue(select(CHEM_POINT.question), "CHEM 110");
    closeAll();
    expect(ui.startQ()).toHaveValue("WI");
    expect(ui.total()).toHaveValue(30);
    expect(select(CHEM_POINT.question)).toHaveValue("CHEM 110");
  });
});

describe("AC-4 summaries", () => {
  it("AC-4 the default summaries of a major with all questions", async () => {
    await bio();
    closeAll();
    summary("When", "Autumn 2026 to Spring 2030. Admitted: not yet");
    summary("What you've finished", "Nothing yet");
    summary("Where you start", "MATH 124; CHEM 142");
  });

  it("AC-4 the default summaries of CS", async () => {
    await start();
    closeAll();
    summary("When", "Autumn 2026 to Spring 2030");
    summary("What you've finished", "Nothing yet");
    summary("Where you start", "CSE 121");
  });

  it("AC-4 the summaries of HCDE: the admission label in lower case at the first letter", async () => {
    await start({ search: "?major=hcde" });
    closeAll();
    summary("When", "Autumn 2026 to Spring 2030. Admitted: not yet, I'm in another major or undecided");
    summary("What you've finished", "Nothing yet");
  });

  it("section 6: a capital I stays when the first word is I or I'm", async () => {
    await start({ search: "?major=hcde" });
    openGroup("When");
    setValue(select(HCDE_MAJOR.admission.question), "engineering");
    closeAll();
    summary("When", "Autumn 2026 to Spring 2030. Admitted: I'm in Engineering Undeclared");
    openGroup("When");
    setValue(select(HCDE_MAJOR.admission.question), "admitted");
    closeAll();
    summary("When", "Autumn 2026 to Spring 2030. Admitted: yes, I'm in HCDE");
  });

  it.each([
    ["I am in another major", "I am in another major"],
    ["In another major", "in another major"],
    ["International student", "international student"],
  ])("section 6: the label %s is shown as %s", async (label, shown) => {
    const admission = {
      question: HCDE_MAJOR.admission.question, default: "x", options: [{ id: "x", label }],
    };
    await start({ search: "?major=hcde", majors: [{ ...HCDE_MAJOR, admission }] });
    closeAll();
    summary("When", `Autumn 2026 to Spring 2030. Admitted: ${shown}`);
  });

  it.each([
    ["WI", "2027", "SU", "2029", "Winter 2027 to Summer 2029"],
    ["SP", "2024", "AU", "2034", "Spring 2024 to Autumn 2034"],
    ["SU", "2026", "WI", "2027", "Summer 2026 to Winter 2027"],
  ])("AC-4 When: %s %s to %s %s", async (sq, sy, gq, gy, text) => {
    await start();
    setValue(ui.startQ(), sq);
    setValue(ui.startY(), sy);
    setValue(ui.gradQ(), gq);
    setValue(ui.gradY(), gy);
    openGroup("What you've finished");
    summary("When", text);
  });

  it.each([
    [1, "", "1 class"],
    [2, "", "2 classes"],
    [0, "1", "1 other credit"],
    [0, "30", "30 other credits"],
    [2, "30", "2 classes, 30 other credits"],
    [1, "1", "1 class, 1 other credit"],
    [2, "1", "2 classes, 1 other credit"],
    [1, "45", "1 class, 45 other credits"],
    [0, "0", "Nothing yet"],
    [1, "0", "1 class"],
    [2, "0", "2 classes"],
  ])("AC-4 What you've finished: %i classes and total '%s'", async (n, total, text) => {
    await start();
    for (const id of ["CSE 121", "CSE 122"].slice(0, n)) pickCourse(id);
    setNum(ui.total(), total);
    openGroup("When");
    summary("What you've finished", text);
  });

  it("AC-4 removing the course brings back Nothing yet", async () => {
    await start();
    pickCourse("CSE 121");
    fireEvent.click(button("Remove CSE 121"));
    openGroup("When");
    summary("What you've finished", "Nothing yet");
  });

  it.each([
    [[["Social Sciences", 5]], "5 other credits"],
    [[["Social Sciences", 5], ["Diversity", 3]], "8 other credits"],
    [[["Diversity", 1]], "1 other credit"],
  ] as [[string, number][], string][])(
    "section 5: only Advanced area fields %j give their sum, '%s'",
    async (areas, text) => {
      await start();
      fireEvent.click(ui.advanced());
      for (const [name, n] of areas) setNum(ui.area(name), n);
      openGroup("When");
      summary("What you've finished", text);
    },
  );

  it("section 5: with a total and area fields, the total counts; courses come first", async () => {
    await start();
    pickCourse("CSE 121");
    setNum(ui.total(), 20);
    fireEvent.click(ui.advanced());
    setNum(ui.area("Social Sciences"), 5);
    openGroup("When");
    summary("What you've finished", "1 class, 20 other credits");
  });

  it("section 6: the Plan section's heading is Plan your quarters", async () => {
    await start();
    expect(screen.getByRole("heading", { name: "Plan your quarters" })).toBeInTheDocument();
  });

  it("AC-4 Where you start: a chosen sequence follows the course ids", async () => {
    await bio();
    setValue(select(SEQUENCE.question), "short");
    setValue(select(MATH_POINT.question), "MATH 120");
    openGroup("When");
    summary("Where you start", "MATH 120; CHEM 142; Short series: CHEM 120, 220 and 221");
    chooseForMe();
    openGroup("When");
    summary("Where you start", "MATH 120; CHEM 142");
  });

  it("AC-4 two chosen sequences, each label in order", async () => {
    const other = {
      id: "physics", question: "Which physics sequence do you want?",
      choices: [{ id: "a", label: "Algebra" }, { id: "b", label: "Calculus based" }],
    };
    await bio({ majors: [{ ...BIO, sequences: [SEQUENCE, other] }] });
    setValue(select(other.question), "b");
    openGroup("When");
    summary("Where you start", "MATH 124; CHEM 142; Calculus based");
    setValue(select(SEQUENCE.question), "short");
    openGroup("When");
    summary("Where you start",
      "MATH 124; CHEM 142; Short series: CHEM 120, 220 and 221; Calculus based");
  });
});

describe("AC-4, AC-19 the always visible part", () => {
  it("AC-4 the slider goes from 1 to 20 in steps of 1, at 15", async () => {
    await start();
    const el = slider();
    expect(el.tagName).toBe("INPUT");
    expect(el.type).toBe("range");
    expect(el).toHaveAttribute("min", "1");
    expect(el).toHaveAttribute("max", "20");
    expect(el.step === "" || el.step === "1").toBe(true);
    expect(el).toHaveValue("15");
    expect(el).toHaveAttribute("aria-valuetext", "Up to 15 credits");
    expect(screen.getByText("Up to 15")).toBeInTheDocument();
  });

  it.each([1, 2, 14, 16, 19, 20])("R8 AC-19 the slider's text at %i", async (n) => {
    await start();
    setSlider(n);
    expect(screen.getByText(`Up to ${n}`)).toBeInTheDocument();
    expect(screen.queryByText("Up to 15")).toBeNull();
    // R8: one credit is singular
    expect(slider()).toHaveAttribute("aria-valuetext", `Up to ${n} credit${n === 1 ? "" : "s"}`);
  });

  it("AC-4 before the first answer there is Build plan and not the updates text", async () => {
    await start();
    expect(ui.build()).toBeEnabled();
    expect(screen.queryByText(UPDATES)).toBeNull();
  });

  it.each([["a plan", () => okPlan(BASIC)], ["doesn't fit", noFit]])(
    "AC-4 after %s: no Build plan, the text is there and all groups are closed",
    async (_n, plan) => {
      await bio({ plan });
      openGroup("Where you start");
      fake();
      await build();
      expect(maybeButton("Build plan")).toBeNull();
      expect(screen.getByText(UPDATES)).toBeInTheDocument();
      expect(expanded()).toEqual([]);
    },
  );

  it("AC-4 a later answer doesn't close the group the student opened", async () => {
    const { api } = await bio({ plan: () => okPlan(BASIC) });
    fake();
    await build();
    openGroup("What you've finished");
    setNum(ui.total(), 30);
    await tick(400);
    expect(api.posts()).toHaveLength(2);
    expect(expanded()).toEqual(["What you've finished"]);
  });

  it.each([
    ["a rejected request", rejected],
    ["a 422", () => invalid("start is after graduate_by")],
  ])("AC-12 after %s on the first try Build plan stays", async (_n, plan) => {
    await start({ plan });
    fake();
    await build();
    expect(ui.build()).toBeEnabled();
    expect(screen.queryByText(UPDATES)).toBeNull();
  });
});

describe("section 5: long option texts are shown below the select", () => {
  const L32 = "x".repeat(31) + "y";
  const L33 = "x".repeat(32) + "z";
  const major = {
    ...HCDE_MAJOR,
    admission: {
      question: HCDE_MAJOR.admission.question,
      default: "s",
      options: [
        { id: "s", label: "Short" },
        { id: "a", label: L32 },
        { id: "b", label: L33 },
      ],
    },
  };
  const below = (el: Element, label: string) =>
    Array.from(document.querySelectorAll("body *")).filter(
      (e) => !/^(OPTION|SELECT)$/.test(e.tagName) && norm(e) === label && follows(el, e),
    );

  it("section 5: 32 characters not repeated; 33 repeated; back to short gone", async () => {
    expect([L32.length, L33.length]).toEqual([32, 33]);
    await start({ search: "?major=hcde", majors: [major] });
    openGroup("When");
    const el = select(major.admission.question);
    expect(below(el, "Short")).toHaveLength(0);
    setValue(el, "a");
    expect(below(el, L32)).toHaveLength(0);
    setValue(el, "b");
    expect(below(el, L33).length).toBeGreaterThan(0);
    setValue(el, "s");
    expect(below(el, L33)).toHaveLength(0);
    expect(below(el, "Short")).toHaveLength(0);
  });

  it("section 5: a long default is shown at once", async () => {
    await start({
      search: "?major=hcde",
      majors: [{ ...major, admission: { ...major.admission, default: "b" } }],
    });
    openGroup("When");
    expect(below(select(major.admission.question), L33).length).toBeGreaterThan(0);
  });

  it("section 5: a long sequence choice and a long starting option are shown too", async () => {
    const point = {
      ...MATH_POINT,
      options: [
        { course: "MATH 120", label: "Precalculus because you have not had it for years" },
        { course: "MATH 124", label: "Calculus" },
      ],
    };
    await bio({ majors: [{ ...BIO, starting_points: [point] }] });
    openGroup("Where you start");
    const seq = select(SEQUENCE.question);
    setValue(seq, "full");
    expect(below(seq, SEQUENCE.choices[0].label).length).toBeGreaterThan(0);
    const math = select(point.question);
    const long = "MATH 120: " + point.options[0].label;
    expect(below(math, long)).toHaveLength(0);
    setValue(math, "MATH 120");
    expect(below(math, long).length).toBeGreaterThan(0);
  });
});

// ---------- AC-5: the request body is what the site sent before the redesign ----------

interface Case {
  name: string;
  id: Id;
  change?: () => void;
  body: object;
}
const area = (label: string, v: string | number) => {
  if (ui.advanced().getAttribute("aria-expanded") !== "true") fireEvent.click(ui.advanced());
  setNum(ui.area(label), v);
};
const dates = (sq: string, sy: string, gq: string, gy: string) => () => {
  setValue(ui.startQ(), sq);
  setValue(ui.startY(), sy);
  setValue(ui.gradQ(), gq);
  setValue(ui.gradY(), gy);
};
const CASES: Case[] = [
  { name: "defaults CS", id: "cs", body: {} },
  { name: "defaults HCDE (admission, no starting points)", id: "hcde", body: {} },
  { name: "defaults with admission, two starting points and a sequence", id: "biology", body: {} },
  {
    name: "admission chosen", id: "hcde",
    change: () => setValue(select(HCDE_MAJOR.admission.question), "engineering"),
    body: { admission: "engineering" },
  },
  {
    name: "starting course chosen", id: "cs",
    change: () => setValue(select("Where are you starting in programming?"), "CSE 123"),
    body: { starting_points: { programming: "CSE 123" } },
  },
  {
    name: "starting points, admission and sequence chosen", id: "biology",
    change: () => {
      setValue(select(MATH_POINT.question), "MATH 120");
      setValue(select(CHEM_POINT.question), "CHEM 110");
      setValue(select(SEQUENCE.question), "full");
      setValue(select(BIO_ADMISSION.question), "admitted");
    },
    body: {
      admission: "admitted",
      starting_points: { math: "MATH 120", chemistry: "CHEM 110" },
      sequences: { chemistry: "full" },
    },
  },
  {
    name: "completed courses keep the picked order", id: "cs",
    change: () => ["CSE 311", "CSE 121", "MATH 124"].forEach(pickCourse),
    body: { completed: ["CSE 311", "CSE 121", "MATH 124"] },
  },
  {
    name: "total credits only", id: "cs",
    change: () => setNum(ui.total(), 45),
    body: { completed_credits: { TOTAL: 45 } },
  },
  {
    name: "total 0 is sent", id: "cs",
    change: () => setNum(ui.total(), 0),
    body: { completed_credits: { TOTAL: 0 } },
  },
  {
    name: "total 400 is sent", id: "cs",
    change: () => setNum(ui.total(), 400),
    body: { completed_credits: { TOTAL: 400 } },
  },
  {
    name: "area credits without a total", id: "cs",
    change: () => area("Social Sciences", 5),
    body: { completed_credits: { SSc: 5 } },
  },
  {
    name: "all eight areas", id: "cs",
    change: () => AREA_LABELS.forEach((l, i) => area(l, i + 1)),
    body: { completed_credits: Object.fromEntries(AREA_CODES.map((c, i) => [c, i + 1])) },
  },
  {
    name: "total equal to the areas' sum, with a course", id: "biology",
    change: () => {
      pickCourse("MATH 124");
      setNum(ui.total(), 15);
      area("Arts and Humanities", 10);
      area("English Composition", 5);
    },
    body: { completed: ["MATH 124"], completed_credits: { TOTAL: 15, "A&H": 10, C: 5 } },
  },
  {
    name: "summer ticked", id: "cs",
    change: () => fireEvent.click(ui.summer()),
    body: { include_summer: true },
  },
  {
    name: "summer start", id: "cs",
    change: dates("SU", "2027", "SP", "2030"),
    body: { start: "SU2027", include_summer: true },
  },
  {
    name: "summer graduation", id: "hcde",
    change: dates("AU", "2026", "SU", "2030"),
    body: { graduate_by: "SU2030", include_summer: true },
  },
  {
    name: "other dates without summer", id: "cs",
    change: dates("WI", "2025", "AU", "2033"),
    body: { start: "WI2025", graduate_by: "AU2033" },
  },
  { name: "slider at 1", id: "cs", change: () => setSlider(1), body: { max_credits: 1 } },
  { name: "slider at 20", id: "cs", change: () => setSlider(20), body: { max_credits: 20 } },
];

describe("AC-5 request bodies", () => {
  it.each(CASES)("AC-5 Build plan: $name", async ({ id, change, body }) => {
    const { api } = await start({ search: `?major=${id}`, plan: () => okPlan(BASIC) });
    change?.();
    closeAll();
    fake();
    await build();
    expect(api.bodies()).toEqual([{ ...defaultBody(id), ...body }]);
    const [url, init] = api.posts()[0];
    expect(String(url)).toBe("http://127.0.0.1:8000/plan");
    expect(new Headers(init.headers).get("content-type")).toBe("application/json");
  });

  it.each(CASES.filter((c) => c.change))(
    "AC-5 AC-6 the live update sends the same body: $name",
    async ({ id, change, body }) => {
      const { api } = await start({ search: `?major=${id}`, plan: () => okPlan(BASIC) });
      fake();
      await build();
      change!();
      await tick(400);
      expect(api.bodies()).toHaveLength(2);
      expect(api.bodies()[1]).toEqual({ ...defaultBody(id), ...body });
    },
  );

  it("AC-19 dates in the wrong order: today's server message, first try and update", async () => {
    const message = "start is after graduate_by";
    const { api } = await start({
      plan: (b) => (b.start === "AU2030" ? invalid(message) : okPlan(BASIC)),
    });
    setValue(ui.startY(), "2030");
    setValue(ui.gradY(), "2027");
    fake();
    await build();
    expect(api.bodies()[0]).toEqual({
      ...defaultBody("cs"), start: "AU2030", graduate_by: "SP2027",
    });
    expect(within(ui.results()).getByRole("alert")).toHaveTextContent(message);
    setValue(ui.startY(), "2026");
    await build();
    expect(screen.getByRole("table")).toBeInTheDocument();
    setValue(ui.startY(), "2030");
    await tick(400);
    expect(norm(ui.results())).toContain(message);
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(button("Try again")).toBeEnabled();
  });
});
