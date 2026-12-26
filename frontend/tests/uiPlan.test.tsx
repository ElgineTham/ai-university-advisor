/** specs/website-redesign.md, sections 7 and 9: AC-7, AC-9, AC-14, AC-18. */
import { describe, expect, it, vi } from "vitest";
import { HCDE_AREAS } from "./fixtures";
import { classButton, fireEvent, norm, readBlob, screen, ui, within } from "./helpers";
import {
  NOTHING_LEFT, SENTENCE, allMarks, button, cells, fullName, marks, noFit, noTable, okPlan,
  planOf, planned, politeRegions, press, resultsText, row, rows, sentence, serverError, setSlider,
  switchMajor, table, tick, doesntFit,
} from "./redesign";

type P = ReturnType<typeof planOf>;
// Each update moves the slider one down, so that a doesn't-fit answer's search (upwards)
// only meets plans that are never shown.
let step = 15;
/** The first plan by Build plan, then one for each `next()`. */
async function first(...plans: (P | "nofit")[]) {
  step = 15;
  return planned({
    plan: (b) => {
      const p = plans[Math.max(0, 15 - b.max_credits)];
      return p === "nofit" ? noFit() : okPlan(p);
    },
  });
}
async function next() {
  setSlider(--step);
  await tick(401);
}

const q = (courses: string[], slots: string[] = []) => [courses, slots] as const;
const TERMS = ["AU2026", "WI2027", "SP2027", "AU2027"];
const P = (...quarters: (readonly [string[], string[]])[]) =>
  planOf(quarters.map(([c, s], i) => [TERMS[i], [...c], [...s]]));

const A = P(q(["CSE 121", "MATH 124"]), q(["CSE 122", "MATH 125"]), q(["CSE 123"]));

interface Diff {
  name: string;
  to: P;
  text: string;
  marks: Record<string, string[]>;
}
const DIFFS: Diff[] = [
  {
    name: "one added",
    to: P(q(["CSE 121", "MATH 124"]), q(["CSE 122", "MATH 125"]), q(["CSE 123", "CSE 311"])),
    text: "1 class added.",
    marks: { "CSE 311": ["New"] },
  },
  {
    name: "two added",
    to: P(q(["CSE 121", "MATH 124"]), q(["CSE 122", "MATH 125"]),
      q(["CSE 123", "CSE 311", "CSE 312"])),
    text: "2 classes added.",
    marks: { "CSE 311": ["New"], "CSE 312": ["New"] },
  },
  {
    name: "one removed",
    to: P(q(["CSE 121", "MATH 124"]), q(["CSE 122"]), q(["CSE 123"])),
    text: "1 class removed.",
    marks: {},
  },
  {
    name: "two removed",
    to: P(q(["CSE 121"]), q(["CSE 122"]), q(["CSE 123"])),
    text: "2 classes removed.",
    marks: {},
  },
  {
    name: "one moved",
    to: P(q(["CSE 121", "MATH 124"]), q(["CSE 122"]), q(["CSE 123", "MATH 125"])),
    text: "1 class moved.",
    marks: { "MATH 125": ["Moved"] },
  },
  {
    name: "two swapped",
    to: P(q(["CSE 121", "MATH 124"]), q(["CSE 123", "MATH 125"]), q(["CSE 122"])),
    text: "2 classes moved.",
    marks: { "CSE 122": ["Moved"], "CSE 123": ["Moved"] },
  },
  {
    name: "added and removed",
    to: P(q(["CSE 121", "MATH 124"]), q(["CSE 122", "CSE 311"]), q(["CSE 123"])),
    text: "1 class added, 1 removed.",
    marks: { "CSE 311": ["New"] },
  },
  {
    name: "added and moved",
    to: P(q(["CSE 121", "MATH 124"]), q(["CSE 122", "CSE 311", "CSE 312"]),
      q(["CSE 123", "MATH 125"])),
    text: "2 classes added, 1 moved.",
    marks: { "CSE 311": ["New"], "CSE 312": ["New"], "MATH 125": ["Moved"] },
  },
  {
    name: "removed and moved",
    to: P(q(["MATH 124", "CSE 122"]), q(["MATH 125"]), q(["CSE 123"])),
    text: "1 class removed, 1 moved.",
    marks: { "CSE 122": ["Moved"] },
  },
  {
    name: "all three",
    to: P(q(["CSE 122", "CSE 123"]), q(["CSE 121", "CSE 311"]), q([])),
    text: "1 class added, 2 removed, 3 moved.",
    marks: { "CSE 121": ["Moved"], "CSE 122": ["Moved"], "CSE 123": ["Moved"], "CSE 311": ["New"] },
  },
  {
    name: "gen-eds only: one more",
    to: P(q(["CSE 121", "MATH 124"], ["A&H"]), q(["CSE 122", "MATH 125"]), q(["CSE 123"])),
    text: "Only gen-eds and electives changed.",
    marks: {},
  },
  {
    name: "nothing changed",
    to: P(q(["CSE 121", "MATH 124"]), q(["CSE 122", "MATH 125"]), q(["CSE 123"])),
    text: "Same plan as before.",
    marks: {},
  },
  {
    name: "order within a quarter only",
    to: P(q(["MATH 124", "CSE 121"]), q(["MATH 125", "CSE 122"]), q(["CSE 123"])),
    text: "Same plan as before.",
    marks: {},
  },
];

describe("AC-7 what changed", () => {
  it("AC-7 the first plan has no sentence and no marks", async () => {
    await first(A);
    expect(sentence()).toBeNull();
    expect(allMarks()).toEqual({});
  });

  it.each(DIFFS)("AC-7 $name: '$text'", async ({ to, text, marks: expected }) => {
    await first(A, to);
    await next();
    expect(sentence()).toBe(text);
    expect(allMarks()).toEqual(expected);
  });

  it.each([
    ["a slot moved", P(q(["CSE 121"], []), q([], ["A&H"]))],
    ["a slot changed", P(q(["CSE 121"], ["SSc"]), q([]))],
    ["a slot removed", P(q(["CSE 121"]), q([]))],
    ["an elective added", P(q(["CSE 121"], ["A&H", "ELECTIVE"]), q([]))],
  ])("AC-7 gen-eds only, %s", async (_n, to) => {
    await first(P(q(["CSE 121"], ["A&H"]), q([])), to);
    await next();
    expect(sentence()).toBe("Only gen-eds and electives changed.");
  });

  it("AC-7 the sentence is in a polite live region above the plan", async () => {
    await first(A, DIFFS[0].to);
    await next();
    const region = politeRegions().find((e) => SENTENCE.test(norm(e)))!;
    expect(region).toBeDefined();
    expect(region.getAttribute("aria-live")).not.toBe("assertive");
    expect(region.closest('[aria-live="assertive"],[role="alert"]')).toBeNull();
    expect(region.contains(table())).toBe(false);
    expect(
      region.compareDocumentPosition(table()) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("AC-7 marks and sentence last until the next update only", async () => {
    await first(A, DIFFS[0].to, DIFFS[0].to);
    await next();
    expect(allMarks()).toEqual({ "CSE 311": ["New"] });
    await next();
    expect(allMarks()).toEqual({});
    expect(sentence()).toBe("Same plan as before.");
  });

  it("AC-7 each update compares with the plan shown before it", async () => {
    const without = P(q(["CSE 121", "MATH 124"]), q(["CSE 122"]), q(["CSE 123"]));
    await first(A, without, A);
    await next();
    expect(sentence()).toBe("1 class removed.");
    await next();
    expect(sentence()).toBe("1 class added.");
    expect(allMarks()).toEqual({ "MATH 125": ["New"] });
  });

  it("AC-7 after doesn't fit, compares with the last plan shown", async () => {
    await first(A, "nofit", DIFFS[0].to);
    await next();
    expect(doesntFit()).not.toBeNull();
    expect(sentence()).toBeNull();
    await next();
    expect(sentence()).toBe("1 class added.");
    expect(allMarks()).toEqual({ "CSE 311": ["New"] });
  });

  it("AC-7 a first plan after doesn't fit has no sentence and no marks", async () => {
    await first("nofit", A);
    await next();
    expect(rows()).toHaveLength(3);
    expect(sentence()).toBeNull();
    expect(allMarks()).toEqual({});
  });

  it("AC-7 after a failed update, compares with the plan still shown", async () => {
    let n = 0;
    await planned({ plan: () => [okPlan(A), serverError(), okPlan(DIFFS[0].to)][n++] });
    setSlider(16);
    await tick(401);
    setSlider(17);
    await tick(401);
    expect(sentence()).toBe("1 class added.");
  });

  it("AC-7 switching majors starts over", async () => {
    let n = 0;
    await planned({ plan: () => okPlan([A, DIFFS[0].to, A][n++]) });
    setSlider(16);
    await tick(401);
    await switchMajor("hcde");
    expect(sentence()).toBeNull();
    await press("Build plan");
    expect(sentence()).toBeNull();
    expect(allMarks()).toEqual({});
  });
});

describe("AC-9 the plan", () => {
  const PLAN = planOf([
    ["AU2026", ["CSE 121", "MATH 124"], ["SSc", "A&H", "SSc", "A&H", "A&H", "ELECTIVE"]],
    ["WI2027", [], ["XYZ", "ELECTIVE", "XYZ", "ELECTIVE"]],
    ["SP2027", ["CSE 122"], []],
    ["AU2027", [], []],
  ]);
  const show = (plan: P, opts = {}) => planned({ plan: () => okPlan(plan), ...opts });

  it("AC-9 one table, four headers, one row per quarter in order", async () => {
    await show(PLAN);
    expect(screen.getAllByRole("table")).toHaveLength(1);
    expect(within(table()).getAllByRole("columnheader").map((h) => norm(h))).toEqual(
      ["Quarter", "Courses", "Gen-ed and electives", "Credits"],
    );
    expect(rows().map((r) => norm(cells(r)[0]))).toEqual(
      ["Autumn 2026", "Winter 2027", "Spring 2027", "Autumn 2027"],
    );
    for (const r of rows()) expect(cells(r)).toHaveLength(4);
  });

  it("AC-9 a class is a button with id and title", async () => {
    await show(PLAN);
    const names = within(cells(row("Autumn 2026"))[1]).getAllByRole("button");
    expect(names).toHaveLength(2);
    expect(names[0]).toHaveAccessibleName(fullName("CSE 121"));
    expect(names[1]).toHaveAccessibleName(fullName("MATH 124"));
  });

  it("AC-9 equal gen-eds are joined, in order of first appearance, with no ×1", async () => {
    await show(PLAN);
    const text = norm(cells(row("Autumn 2026"))[2]);
    const at = ["Social Sciences ×2", "Arts and Humanities ×3", "Free elective"].map((s) =>
      text.indexOf(s));
    expect(at.every((n) => n >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(text.split("Social Sciences")).toHaveLength(2);
    expect(text.split("Arts and Humanities")).toHaveLength(2);
    expect(text).not.toContain("×1");
    expect(text).not.toContain("Free elective ×");
    const winter = norm(cells(row("Winter 2027"))[2]);
    expect(winter).toContain("XYZ ×2");
    expect(winter).toContain("Free elective ×2");
    expect(winter.indexOf("XYZ")).toBeLessThan(winter.indexOf("Free elective"));
  });

  it("AC-9 joins are per quarter, not over the plan", async () => {
    await show(planOf([["AU2026", [], ["A&H"]], ["WI2027", [], ["A&H"]]]));
    expect(resultsText()).not.toContain("×");
  });

  it("AC-9 the two texts for quarters without classes", async () => {
    await show(PLAN);
    expect(norm(row("Winter 2027"))).toContain("Gen-eds and electives only");
    expect(norm(row("Winter 2027"))).not.toContain("Nothing planned");
    expect(norm(row("Autumn 2027"))).toContain("Nothing planned");
    expect(norm(row("Autumn 2027"))).not.toContain("Gen-eds and electives only");
    for (const term of ["Autumn 2026", "Spring 2027"]) {
      expect(norm(row(term))).not.toMatch(/Gen-eds and electives only|Nothing planned/);
    }
    expect(resultsText()).not.toContain("No classes");
  });

  it("AC-9 the credits stay numbers", async () => {
    await show(PLAN);
    expect(rows().map((r) => norm(cells(r)[3]))).toEqual(["32", "16", "4", "0"]);
  });

  it("AC-9 Download CSV gives the same file as before: nothing joined, ids only", async () => {
    const create = vi.fn((_b: Blob) => "blob:mock-url");
    (URL as any).createObjectURL = create;
    (URL as any).revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    try {
      let n = 0;
      await planned({ plan: () => okPlan([A, PLAN][n++]) });
      setSlider(16);
      await tick(401);
      fireEvent.click(button("Download CSV"));
      vi.useRealTimers();
      expect(await readBlob(create.mock.calls.at(-1)![0])).toBe(
        [
          "Quarter,Courses,Gen-ed and electives,Credits",
          "Autumn 2026,CSE 121; MATH 124,Social Sciences; Arts and Humanities; Social Sciences; " +
            "Arts and Humanities; Arts and Humanities; Free elective,32",
          "Winter 2027,,XYZ; Free elective; XYZ; Free elective,16",
          "Spring 2027,CSE 122,,4",
          "Autumn 2027,,,0",
          "Total,,,52",
        ].join("\n"),
      );
    } finally {
      delete (URL as any).createObjectURL;
      delete (URL as any).revokeObjectURL;
    }
  });

  it.each(["reject", "http500"] as const)(
    "AC-14 course list %s: ids alone, and the plan and marks still work",
    async (courses) => {
      let n = 0;
      await planned({ courses, plan: () => okPlan([A, DIFFS[0].to][n++]) });
      for (const id of ["CSE 121", "MATH 124", "CSE 122", "MATH 125", "CSE 123"]) {
        expect(classButton(id)).toHaveAccessibleName(id);
      }
      setSlider(16);
      await tick(401);
      expect(marks("CSE 311", "CSE 311")).toEqual(["New"]);
    },
  );

  it("section 9: a course that isn't in the loaded list is shown by id", async () => {
    await show(planOf([["AU2026", ["ZZZ 999"]]]));
    expect(classButton("ZZZ 999")).toHaveAccessibleName("ZZZ 999");
  });
});

describe("AC-9 the notes", () => {
  const BEFORE = "Before you rely on this plan";
  const MORE = "More about this plan";
  const IGNORED = "Not in our course list, ignored: ENGL 131";
  const DRAFT =
    "HCDE plans are a draft. No HCDE adviser has checked them yet, so confirm yours with one.";
  const ADMISSION =
    "This plan assumes you're admitted for Autumn 2027. That's the earliest possible, and it isn't guaranteed.";
  const LANGUAGE =
    "Your degree also needs a foreign language: up to 15 credits, or none if you took enough in high school. This plan doesn't include it. You can use elective slots for it.";
  const OVERLAP =
    "CSE 121 overlaps with CSE 142. UW doesn't give full credit for both, so check with an adviser whether you need both.";
  const DONE =
    "MATH 126 and MATH 136 overlap. UW doesn't give full credit for both, so we counted only one.";
  const SUGGESTED = "These courses are suggestions, and others count too: MATH 124, CSE 122.";
  const SEQ = "Chemistry sequence: Short series.";

  const HCDE_LANG = {
    id: "hcde", short: "HCDE", title: "Human Centered Design & Engineering", draft: true,
    examples: ["a", "b", "c"], advising: { label: "x", url: "https://example.edu" },
    starting_points: [], areas: HCDE_AREAS, foreign_language: 15 as number | null,
    admission: null,
  };
  const plain = { ...HCDE_LANG, draft: false, foreign_language: null };
  const FULL = {
    ignored_completed: ["ENGL 131"],
    admission: { path: "other", assumed: false, opens: "AU2027" },
    suggested: ["MATH 124", "CSE 122"],
    overlaps: [{ course: "CSE 121", with: "CSE 142" }, { course: "MATH 126", with: "MATH 136" }],
  };
  const sequences = [
    { id: "chemistry", choice: "short", option: "s", label: "Short series", assumed: false },
  ];

  async function show(extra: object, top: object = {}, major: object = HCDE_LANG) {
    await planned({
      search: "?major=hcde",
      majors: [major],
      plan: () => okPlan({ ...A, ...extra }, top),
    });
  }
  /** The smallest block around the title "Before you rely on this plan" that has `note`. */
  function beforeGroup(note: string) {
    let el: HTMLElement | null = within(ui.results()).getByText(BEFORE);
    while (el && !norm(el).includes(note)) el = el.parentElement;
    expect(el, `"${note}" near "${BEFORE}"`).not.toBeNull();
    return el!;
  }
  const more = () => {
    const d = within(ui.results()).getByText(MORE).closest("details");
    expect(d, `"${MORE}" is a details`).not.toBeNull();
    return d as HTMLDetailsElement;
  };
  const inOrder = (text: string, parts: string[]) => {
    const at = parts.map((s) => text.indexOf(s));
    expect(at, parts.join(" | ")).not.toContain(-1);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
  };

  it("AC-9 'Before you rely on this plan' is open, with the notes in order", async () => {
    await show(FULL, { sequences });
    const group = beforeGroup(IGNORED);
    inOrder(norm(group), [BEFORE, IGNORED, DRAFT, ADMISSION, LANGUAGE, OVERLAP, DONE]);
    expect(norm(group)).not.toContain(SUGGESTED);
    expect(norm(group)).not.toContain(SEQ);
    expect(norm(group)).not.toContain(MORE);
    expect(group.querySelector("table")).toBeNull();
    const title = within(ui.results()).getByText(BEFORE);
    expect(title.closest("details:not([open])")).toBeNull();
  });

  it("AC-9 'More about this plan' is closed at first, sequences then suggestions", async () => {
    await show(FULL, { sequences });
    const d = more();
    expect(d.open).toBe(false);
    expect(d.querySelector("summary")).toHaveTextContent(MORE);
    inOrder(norm(d), [MORE, SEQ, SUGGESTED]);
    for (const note of [IGNORED, DRAFT, ADMISSION, LANGUAGE, OVERLAP, DONE]) {
      expect(norm(d)).not.toContain(note);
    }
    fireEvent.click(d.querySelector("summary")!);
    expect(within(d).getByText(SUGGESTED)).toBeVisible();
  });

  it("AC-9 each note appears once", async () => {
    await show(FULL, { sequences });
    for (const note of [IGNORED, DRAFT, ADMISSION, LANGUAGE, OVERLAP, DONE, SUGGESTED, SEQ]) {
      expect(resultsText().split(note), note).toHaveLength(2);
    }
  });

  it("AC-9 both groups are left out when empty", async () => {
    await show({}, {}, plain);
    expect(screen.queryByText(BEFORE)).toBeNull();
    expect(screen.queryByText(MORE)).toBeNull();
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it.each([
    ["ignored", { ignored_completed: ["ENGL 131"] }, plain, IGNORED],
    ["draft", {}, { ...plain, draft: true }, DRAFT],
    ["admission", { admission: FULL.admission }, plain, ADMISSION],
    ["language", {}, { ...plain, foreign_language: 15 }, LANGUAGE],
    ["overlap", { overlaps: [FULL.overlaps[1]] }, plain, DONE],
  ])("AC-9 only the %s note: the first group alone", async (_n, extra, major, note) => {
    await show(extra, {}, major);
    expect(norm(beforeGroup(note))).toContain(note);
    expect(screen.queryByText(MORE)).toBeNull();
  });

  it.each([
    ["suggestions", { suggested: FULL.suggested }, {}, SUGGESTED],
    ["sequences", {}, { sequences }, SEQ],
  ])("AC-9 only %s: the second group alone", async (_n, extra, top, note) => {
    await show(extra, top, plain);
    expect(screen.queryByText(BEFORE)).toBeNull();
    expect(norm(more())).toContain(note);
  });

  it("AC-9 the notes follow the latest plan", async () => {
    let n = 0;
    await planned({
      search: "?major=hcde", majors: [plain],
      plan: () => okPlan(n++ === 0 ? { ...A, ...FULL } : A),
    });
    setSlider(16);
    await tick(401);
    expect(screen.queryByText(BEFORE)).toBeNull();
    expect(screen.queryByText(MORE)).toBeNull();
  });
});

describe("AC-18 no quarters left", () => {
  const EMPTY = planOf([]);

  it("AC-18 as the first answer: the text, no table, no Download, no Build plan", async () => {
    await planned({ plan: () => okPlan(EMPTY) });
    expect(screen.getByText(NOTHING_LEFT)).toBeInTheDocument();
    expect(noTable()).toBe(true);
    expect(screen.queryByRole("button", { name: "Download CSV" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Build plan" })).toBeNull();
    expect(sentence()).toBeNull();
  });

  it("AC-18 after an update, and back to a plan", async () => {
    let n = 0;
    await planned({ plan: () => okPlan([A, EMPTY, A][n++]) });
    setSlider(16);
    await tick(401);
    expect(screen.getByText(NOTHING_LEFT)).toBeInTheDocument();
    expect(noTable()).toBe(true);
    expect(screen.queryByRole("button", { name: "Download CSV" })).toBeNull();
    expect(sentence()).toBe("5 classes removed.");
    setSlider(17);
    await tick(401);
    expect(screen.queryByText(NOTHING_LEFT)).toBeNull();
    expect(sentence()).toBe("5 classes added.");
    expect(Object.values(allMarks())).toEqual(Array(5).fill(["New"]));
  });
});
