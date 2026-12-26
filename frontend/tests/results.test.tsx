import { describe, expect, it, vi } from "vitest";
import { CS_AREAS, INFEASIBLE, PLAN_A, feasible } from "./fixtures";
import {
  built,
  classButton,
  deferred,
  jsonResponse,
  norm,
  occurrences,
  okJson,
  posted,
  readBlob,
  screen,
  setNum,
  setupApp,
  ui,
  waitFor,
  within,
} from "./helpers";
import { planToCsv } from "../src/csv";

const rows = () => within(ui.results()).getAllByRole("row").slice(1);
const cells = (row: HTMLElement) => Array.from(row.querySelectorAll("td,th")) as HTMLElement[];
const SLOT_NAMES = [
  "English Composition",
  "Reasoning",
  "Additional Writing",
  "Arts and Humanities",
  "Social Sciences",
  "Natural Sciences",
  "Areas of Inquiry",
  "Diversity",
  "Free elective",
];

describe("AC-11 feasible plan", () => {
  it("AC-11 heading, summary text, table headers and download button", async () => {
    const { user } = await setupApp();
    await built(user);
    const res = ui.results();
    expect(within(res).getByRole("heading", { level: 2, name: "Your plan" })).toBeInTheDocument();
    expect(norm(res)).toContain("33 credits planned over 3 quarters");
    const headers = within(res).getAllByRole("columnheader").map((h) => norm(h));
    expect(headers).toEqual(["Quarter", "Courses", "Gen-ed and electives", "Credits"]);
    expect(rows()).toHaveLength(3);
    expect(within(res).getByRole("button", { name: "Download CSV" })).toBeInTheDocument();
  });

  it("AC-11 Autumn 2026 row", async () => {
    const { user } = await setupApp();
    await built(user);
    const c = cells(rows()[0]);
    expect(c).toHaveLength(4);
    expect(norm(c[0])).toBe("Autumn 2026");
    const names = within(c[1]).getAllByRole("button");
    expect(names).toHaveLength(2);
    // redesign, section 9: the id and the title
    expect(names[0]).toHaveAccessibleName("CSE 121 Introduction to Computer Programming I");
    expect(names[1]).toHaveAccessibleName("MATH 124 Calculus with Analytic Geometry I");
    expect(norm(c[2])).toContain("Arts and Humanities");
    expect(occurrences(norm(c[2]), "Free elective")).toBe(0);
    expect(norm(c[3])).toBe("14");
  });

  it("AC-11 Winter 2027 row has gen-eds only, equal slots joined and in order", async () => {
    const { user } = await setupApp();
    await built(user);
    const c = cells(rows()[1]);
    expect(norm(c[0])).toBe("Winter 2027");
    expect(norm(c[1])).toContain("Gen-eds and electives only"); // redesign, section 9
    expect(within(c[1]).queryAllByRole("button")).toHaveLength(0);
    const slots = norm(c[2]);
    const aoi = "Areas of Inquiry (any of A&H, SSc, NSc)";
    expect(slots).toContain(aoi);
    expect(occurrences(slots, "Free elective")).toBe(1);
    expect(slots).toContain("Free elective ×2"); // redesign, section 9
    expect(occurrences(slots, "×")).toBe(1);
    expect(slots.indexOf(aoi)).toBeLessThan(slots.indexOf("Free elective"));
    expect(norm(c[3])).toBe("15");
  });

  it("AC-11 Spring 2027 row", async () => {
    const { user } = await setupApp();
    await built(user);
    const c = cells(rows()[2]);
    expect(norm(c[0])).toBe("Spring 2027");
    const names = within(c[1]).getAllByRole("button");
    expect(names).toHaveLength(1);
    expect(names[0]).toHaveAccessibleName("CSE 311 Foundations of Computing I");
    expect(norm(rows()[2])).not.toContain("Gen-eds and electives only");
    expect(norm(rows()[2])).not.toContain("Nothing planned");
    SLOT_NAMES.forEach((n) => expect(norm(c[2])).not.toContain(n));
    expect(norm(c[2])).toBe("");
    expect(norm(c[3])).toBe("4");
  });

  it("AC-11 shows Summer and Winter term labels", async () => {
    const plan = {
      ...PLAN_A,
      quarters: [
        { term: "SU2027", courses: [], slots: [], credits: 0 },
        { term: "WI2028", courses: [], slots: [], credits: 0 },
      ],
    };
    const { user } = await setupApp({ plan: () => okJson(feasible(plan)) });
    await built(user);
    expect(norm(cells(rows()[0])[0])).toBe("Summer 2027");
    expect(norm(cells(rows()[1])[0])).toBe("Winter 2028");
    for (const row of rows()) expect(norm(row)).toContain("Nothing planned");
  });
});

describe("AC-34 singular quarter", () => {
  it("AC-34 one quarter reads '1 quarter', not '1 quarters'", async () => {
    const plan = { ...PLAN_A, quarters: [PLAN_A.quarters[0]], total_credits: 14 };
    const { user } = await setupApp({ plan: () => okJson(feasible(plan)) });
    await built(user);
    const t = norm(ui.results());
    expect(t).toContain("14 credits planned over 1 quarter");
    expect(t).not.toContain("1 quarters");
  });
});

describe("AC-12 ignored courses", () => {
  it("AC-12 lists ignored_completed ids", async () => {
    const plan = { ...PLAN_A, ignored_completed: ["ENGL 131", "PHYS 121"] };
    const { user } = await setupApp({ plan: () => okJson(feasible(plan)) });
    await built(user);
    expect(norm(ui.results())).toContain(
      "Not in our course list, ignored: ENGL 131, PHYS 121",
    );
  });

  it("AC-12 no ignored text when the list is empty", async () => {
    const { user } = await setupApp();
    await built(user);
    expect(norm(ui.results())).not.toContain("Not in our course list");
  });
});

describe("AC-13 zero quarters", () => {
  it("AC-13 shows the already-met message with no table and no Download", async () => {
    const plan = { ...PLAN_A, quarters: [], total_credits: 0 };
    const { user } = await setupApp({ plan: () => okJson(feasible(plan)) });
    await built(user);
    expect(
      screen.getByText("You've already met every requirement. Nothing left to plan."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByRole("button", { name: "Download CSV" })).toBeNull();
  });
});

describe("AC-14 infeasible", () => {
  async function infeasible() {
    const ctx = await setupApp({ plan: () => okJson(INFEASIBLE) });
    await ctx.user.click(ui.build());
    // redesign, section 8: the view appears when the search up to 20 has found nothing
    await screen.findByText("It doesn't fit with 20 credits per quarter either.");
    const alert = await within(ui.results()).findByRole("alert");
    return { ...ctx, alert };
  }

  it("AC-14 alert content", async () => {
    const { alert } = await infeasible();
    expect(
      within(alert).getByRole("heading", { level: 2, name: "This plan doesn't fit" }),
    ).toBeInTheDocument();
    const t = norm(alert);
    expect(t).toContain("Courses that didn't fit: CSE 421");
    expect(t).toContain(
      "Gen-ed and elective slots that didn't fit: Arts and Humanities, Free elective ×2",
    );
    // redesign, section 8: the raise button is gone, the site searches instead
    expect(screen.queryByRole("button", { name: /Raise max credits/ })).toBeNull();
    // section 6, settled: only the heading and what didn't fit are in the alert
    const later = screen.getByRole("button", { name: "Graduate one quarter later" });
    expect(alert).not.toContainElement(later);
    expect(later.closest('[aria-live], [role="status"]')).toBeNull();
    expect(within(alert).queryAllByRole("button")).toHaveLength(0);
    const none = "It doesn't fit with 20 credits per quarter either.";
    expect(t).not.toContain(none);
    const said = screen.getByText(none);
    expect(alert).not.toContainElement(said);
    expect(said.closest('[aria-live="polite"], [role="status"]')).not.toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("AC-14 omits the unscheduled lines when empty", async () => {
    const body = { ...INFEASIBLE, unscheduled: [], unscheduled_slots: ["A&H"] };
    const { user } = await setupApp({ plan: () => okJson(body) });
    await user.click(ui.build());
    const alert = await within(ui.results()).findByRole("alert");
    expect(norm(alert)).not.toContain("Courses that didn't fit");
    expect(norm(alert)).toContain("Gen-ed and elective slots that didn't fit: Arts and Humanities");
    expect(norm(alert)).not.toContain("×");
  });

  it("AC-14 groups slots by code in first-appearance order", async () => {
    const body = {
      ...INFEASIBLE,
      unscheduled: [],
      unscheduled_slots: ["ELECTIVE", "DIV", "ELECTIVE", "ELECTIVE", "DIV", "XYZ"],
    };
    const { user } = await setupApp({ plan: () => okJson(body) });
    await user.click(ui.build());
    const alert = await within(ui.results()).findByRole("alert");
    expect(norm(alert)).toContain(
      "Gen-ed and elective slots that didn't fit: Free elective ×3, Diversity ×2, XYZ",
    );
  });
});

describe("AC-15 fix buttons", () => {
  const infeasibleOpts = { plan: () => okJson(INFEASIBLE) };

  // Redesign, section 8: "Use <n> credits" takes the place of "Raise max credits to <M>".
  it("AC-15 Use 16 credits sets the slider and shows the found plan", async () => {
    const { api, user } = await setupApp({
      plan: (b) => okJson(b.max_credits >= 16 ? feasible(PLAN_A) : INFEASIBLE),
    });
    // redesign, section 8: the button is there when the student has moved the slider
    setNum(ui.maxCredits(), 14);
    setNum(ui.maxCredits(), 15);
    await user.click(ui.build());
    await user.click(await screen.findByRole("button", { name: "Use 16 credits" }));
    expect(api.bodies().map((b) => b.max_credits)).toEqual([15, 16]);
    expect(ui.maxCredits()).toHaveValue("16");
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it.each([
    ["SP", false, "AU2030", "AU"],
    ["SP", true, "SU2030", "SU"],
    ["AU", false, "WI2031", "WI"],
    ["SU", false, "AU2030", "AU"],
    ["WI", false, "SP2030", "SP"],
  ])(
    "AC-15 Graduate one quarter later from %s (summer %s) sends %s",
    async (from, summer, expected, newQ) => {
      const { api, user } = await setupApp(infeasibleOpts);
      if (summer) await user.click(ui.summer());
      await user.selectOptions(ui.gradQ(), from);
      await user.click(ui.build());
      // redesign, section 8: first the search for a higher limit (16 to 20) finishes
      await screen.findByText("It doesn't fit with 20 credits per quarter either.");
      await user.click(screen.getByRole("button", { name: "Graduate one quarter later" }));
      // nothing ever fits here, so the click is followed by its own search: 6 and 6, no more
      await posted(api, 12);
      // a Summer quarter at either end turns summer on (planner-website.md, section 3)
      expect(api.bodies()[6]).toEqual({
        ...api.bodies()[0], graduate_by: expected, include_summer: summer || newQ === "SU",
      });
      expect(api.bodies().slice(6)).toEqual(
        [15, 16, 17, 18, 19, 20].map((n) => ({ ...api.bodies()[6], max_credits: n })),
      );
      expect(ui.gradQ()).toHaveValue(newQ);
      expect(ui.gradY()).toHaveValue(expected.slice(2));
    },
  );
});

describe("AC-24/25 errors", () => {
  it("AC-24 422 shows the API message in an alert and no table", async () => {
    const { user } = await setupApp({
      plan: () =>
        jsonResponse(422, { error: "invalid_input", message: "start is after graduate_by" }),
    });
    await user.click(ui.build());
    const alert = await within(ui.results()).findByRole("alert");
    expect(norm(alert)).toContain("start is after graduate_by");
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("AC-24 404 with a JSON body also shows its message", async () => {
    const { user } = await setupApp({
      plan: () => jsonResponse(404, { error: "unknown_course", message: "unknown course: 'X'" }),
    });
    await user.click(ui.build());
    const alert = await within(ui.results()).findByRole("alert");
    expect(norm(alert)).toContain("unknown course: 'X'");
  });

  it("AC-25 fetch rejection shows the cannot-reach message", async () => {
    const { user } = await setupApp({
      plan: () => Promise.reject(new TypeError("Failed to fetch")),
    });
    await user.click(ui.build());
    const alert = await within(ui.results()).findByRole("alert");
    expect(norm(alert)).toContain(
      "Can't reach the planner API at http://127.0.0.1:8000. Is it running?",
    );
  });

  it("AC-25 HTTP 500 shows the generic message", async () => {
    const { user } = await setupApp({
      plan: () => new Response("Internal Server Error", { status: 500 }),
    });
    await user.click(ui.build());
    const alert = await within(ui.results()).findByRole("alert");
    expect(norm(alert)).toContain("Something went wrong (HTTP 500).");
  });

  it("AC-25 another non-2xx with an unrelated JSON body shows its status", async () => {
    const { user } = await setupApp({ plan: () => jsonResponse(503, { detail: "down" }) });
    await user.click(ui.build());
    const alert = await within(ui.results()).findByRole("alert");
    expect(norm(alert)).toContain("Something went wrong (HTTP 503).");
  });
});

describe("AC-28 pending state", () => {
  it("AC-28 button disabled while pending, double-click sends one request, gone after", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupApp({ plan: () => d.promise });
    await user.dblClick(ui.build());
    expect(ui.build()).toBeDisabled();
    expect(api.posts()).toHaveLength(1);
    d.resolve(okJson(feasible(PLAN_A)));
    await screen.findByRole("heading", { level: 2, name: "Your plan" });
    // redesign, section 5: after the first plan the button is gone
    expect(screen.queryByRole("button", { name: "Build plan" })).toBeNull();
    expect(api.posts()).toHaveLength(1);
  });

  // Redesign, section 6: the last plan stays visible while a new one is on its way.
  it("AC-28 the previous plan stays until the new response arrives", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupApp({
      plan: (_b, i) => (i === 0 ? okJson(feasible(PLAN_A)) : d.promise),
    });
    await built(user);
    setNum(ui.maxCredits(), 18);
    await posted(api, 2);
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(classButton("CSE 311")).toBeEnabled();
    d.resolve(okJson(feasible(PLAN_A)));
    await screen.findByRole("heading", { level: 2, name: "Your plan" });
  });

  it("AC-28 a new submission clears a previous error", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupApp({
      plan: (_b, i) =>
        i === 0 ? jsonResponse(422, { error: "invalid_input", message: "bad start" }) : d.promise,
    });
    await user.click(ui.build());
    await within(ui.results()).findByRole("alert");
    await user.click(ui.build());
    await waitFor(() => expect(api.posts()).toHaveLength(2));
    expect(within(ui.results()).queryByRole("alert")).toBeNull();
    d.resolve(okJson(feasible(PLAN_A)));
    await screen.findByRole("heading", { level: 2, name: "Your plan" });
  });
});

describe("AC-30 fix button visibility", () => {
  const opts = { plan: () => okJson(INFEASIBLE) };

  // Redesign, section 8: no raise button at any limit (the search is in uiFit.test.tsx).
  it.each([15, 16, 17, 18, 19, 20])("AC-30 max %i has no Raise button", async (cur) => {
    const { user } = await setupApp(opts);
    setNum(ui.maxCredits(), cur);
    await user.click(ui.build());
    await screen.findByText("It doesn't fit with 20 credits per quarter either.");
    expect(screen.queryByRole("button", { name: /Raise max credits/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Use \d+ credits$/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Graduate one quarter later" })).toBeInTheDocument();
  });

  it("AC-30 Graduate one quarter later is hidden at Autumn of the last year", async () => {
    const { user } = await setupApp(opts);
    await user.selectOptions(ui.gradY(), "2034");
    await user.selectOptions(ui.gradQ(), "AU");
    await user.click(ui.build());
    await screen.findByRole("heading", { level: 2, name: "This plan doesn't fit" });
    expect(screen.queryByRole("button", { name: "Graduate one quarter later" })).toBeNull();
  });

  it("AC-30 Graduate one quarter later is shown at Autumn of the year before the last", async () => {
    const { user } = await setupApp(opts);
    await user.selectOptions(ui.gradY(), "2033");
    await user.selectOptions(ui.gradQ(), "AU");
    await user.click(ui.build());
    expect(
      await screen.findByRole("button", { name: "Graduate one quarter later" }),
    ).toBeInTheDocument();
  });
});

describe("AC-31 unknown slot code in the table", () => {
  it("AC-31 XYZ is shown unchanged", async () => {
    const plan = {
      ...PLAN_A,
      quarters: [{ term: "AU2026", courses: ["CSE 121"], slots: ["XYZ"], credits: 4 }],
      total_credits: 4,
    };
    const { user } = await setupApp({ plan: () => okJson(feasible(plan)) });
    await built(user);
    expect(norm(cells(rows()[0])[2])).toContain("XYZ");
  });
});

describe("AC-19 Download CSV", () => {
  it("AC-19 creates a text/csv Blob of planToCsv(PLAN_A) and clicks a download anchor", async () => {
    const create = vi.fn((_b: Blob) => "blob:mock-url");
    const revoke = vi.fn();
    (URL as any).createObjectURL = create;
    (URL as any).revokeObjectURL = revoke;
    const anchors: { download: string }[] = [];
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        anchors.push({ download: this.download });
      });
    try {
      const { user } = await setupApp();
      await built(user);
      await user.click(screen.getByRole("button", { name: "Download CSV" }));
      expect(create).toHaveBeenCalledTimes(1);
      const blob = create.mock.calls[0][0];
      expect(blob).toBeInstanceOf(Blob);
      expect(blob.type).toBe("text/csv");
      expect(await readBlob(blob)).toBe(planToCsv(PLAN_A, CS_AREAS));
      expect(clickSpy).toHaveBeenCalledTimes(1);
      expect(anchors).toEqual([{ download: "uw-course-plan.csv" }]);
    } finally {
      delete (URL as any).createObjectURL;
      delete (URL as any).revokeObjectURL;
    }
  });

  it("AC-31 unknown slot XYZ appears in the downloaded CSV", async () => {
    const plan = {
      ...PLAN_A,
      quarters: [{ term: "AU2026", courses: ["CSE 121"], slots: ["XYZ"], credits: 4 }],
      total_credits: 4,
    };
    const create = vi.fn((_b: Blob) => "blob:mock-url");
    (URL as any).createObjectURL = create;
    (URL as any).revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    try {
      const { user } = await setupApp({ plan: () => okJson(feasible(plan)) });
      await built(user);
      await user.click(screen.getByRole("button", { name: "Download CSV" }));
      const text = await readBlob(create.mock.calls[0][0]);
      expect(text).toBe(
        "Quarter,Courses,Gen-ed and electives,Credits\nAutumn 2026,CSE 121,XYZ,4\nTotal,,,4",
      );
    } finally {
      delete (URL as any).createObjectURL;
      delete (URL as any).revokeObjectURL;
    }
  });
});
