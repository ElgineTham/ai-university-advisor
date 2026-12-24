import { describe, expect, it } from "vitest";
import { planToCsv as toCsv } from "../src/csv";
import { CS_AREAS, PLAN_A } from "./fixtures";

// The names come from the major's `areas` (specs/major-choice.md, section 5).
const planToCsv = (p: any) => toCsv(p, CS_AREAS);

const HEADER = "Quarter,Courses,Gen-ed and electives,Credits";

const plan = (quarters: any[], total: number, ignored: string[] = []) => ({
  degree_name: "Mini CS",
  quarters,
  ignored_completed: ignored,
  total_credits: total,
});

describe("AC-20 planToCsv", () => {
  it("AC-20 PLAN_A produces exactly the specified CSV with no trailing newline", () => {
    const expected = [
      "Quarter,Courses,Gen-ed and electives,Credits",
      "Autumn 2026,CSE 121; MATH 124,Arts and Humanities,14",
      'Winter 2027,,"Areas of Inquiry (any of A&H, SSc, NSc); Free elective; Free elective",15',
      "Spring 2027,CSE 311,,4",
      "Total,,,33",
    ].join("\n");
    const out = planToCsv(PLAN_A);
    expect(out).toBe(expected);
    expect(out.endsWith("\n")).toBe(false);
  });

  it("AC-20 term labels for all four quarters", () => {
    const out = planToCsv(
      plan(
        [
          { term: "AU2026", courses: [], slots: [], credits: 1 },
          { term: "WI2027", courses: [], slots: [], credits: 2 },
          { term: "SP2027", courses: [], slots: [], credits: 3 },
          { term: "SU2027", courses: [], slots: [], credits: 4 },
        ],
        10,
      ),
    );
    expect(out.split("\n")).toEqual([
      HEADER,
      "Autumn 2026,,,1",
      "Winter 2027,,,2",
      "Spring 2027,,,3",
      "Summer 2027,,,4",
      "Total,,,10",
    ]);
  });

  it("AC-20 every slot display name", () => {
    const out = planToCsv(
      plan(
        [
          {
            term: "AU2026",
            courses: [],
            slots: ["C", "RSN", "W", "A&H", "SSc", "NSc", "DIV", "ELECTIVE"],
            credits: 0,
          },
        ],
        0,
      ),
    );
    expect(out.split("\n")[1]).toBe(
      "Autumn 2026,,English Composition; Reasoning; Additional Writing; Arts and Humanities; Social Sciences; Natural Sciences; Diversity; Free elective,0",
    );
  });

  it("AC-20 is deterministic", () => {
    expect(planToCsv(PLAN_A)).toBe(planToCsv(PLAN_A));
  });
});

describe("AC-31 unknown slot in CSV", () => {
  it("AC-31 XYZ is written unchanged", () => {
    const out = planToCsv(
      plan([{ term: "AU2026", courses: ["CSE 121"], slots: ["XYZ"], credits: 4 }], 4),
    );
    expect(out).toBe(`${HEADER}\nAutumn 2026,CSE 121,XYZ,4\nTotal,,,4`);
  });
});

describe("AC-32 quoting and edge cases", () => {
  it("AC-32 a double quote in a course id is wrapped and doubled", () => {
    const out = planToCsv(
      plan([{ term: "AU2026", courses: ['A"B'], slots: [], credits: 5 }], 5),
    );
    expect(out.split("\n")[1]).toBe('Autumn 2026,"A""B",,5');
  });

  it("AC-32 the whole joined field is quoted when any course needs it", () => {
    const out = planToCsv(
      plan([{ term: "AU2026", courses: ['A"B', "CSE 121"], slots: [], credits: 5 }], 5),
    );
    expect(out.split("\n")[1]).toBe('Autumn 2026,"A""B; CSE 121",,5');
  });

  it("AC-32 commas and newlines trigger quoting", () => {
    const out = planToCsv(
      plan(
        [{ term: "AU2026", courses: ["A,B"], slots: [], credits: 1 }],
        1,
      ),
    );
    expect(out.split("\n")[1]).toBe('Autumn 2026,"A,B",,1');
    const nl = planToCsv(
      plan([{ term: "AU2026", courses: ["A\nB"], slots: [], credits: 1 }], 1),
    );
    expect(nl).toBe(`${HEADER}\nAutumn 2026,"A\nB",,1\nTotal,,,1`);
  });

  it("AC-32 fields without special characters are not quoted", () => {
    const out = planToCsv(
      plan([{ term: "AU2026", courses: ["CSE 121", "MATH 124"], slots: ["A&H"], credits: 9 }], 9),
    );
    expect(out.split("\n")[1]).toBe("Autumn 2026,CSE 121; MATH 124,Arts and Humanities,9");
  });

  it("AC-32 a plan with zero quarters", () => {
    expect(planToCsv(plan([], 0))).toBe(`${HEADER}\nTotal,,,0`);
    expect(planToCsv(plan([], 0))).toBe(
      "Quarter,Courses,Gen-ed and electives,Credits\nTotal,,,0",
    );
  });

  it("AC-32 does not mutate its input", () => {
    const input = JSON.parse(JSON.stringify(PLAN_A));
    planToCsv(input);
    expect(input).toEqual(PLAN_A);
    const quoted = plan([{ term: "AU2026", courses: ['A"B'], slots: ["XYZ"], credits: 5 }], 5);
    const copy = JSON.parse(JSON.stringify(quoted));
    planToCsv(quoted);
    expect(quoted).toEqual(copy);
  });
});
