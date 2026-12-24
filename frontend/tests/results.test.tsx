import { describe, expect, it, vi } from "vitest";
import { CS_AREAS, INFEASIBLE, PLAN_A, feasible } from "./fixtures";
import {
  built,
  deferred,
  jsonResponse,
  norm,
  occurrences,
  okJson,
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
    expect(names[0]).toHaveAccessibleName("CSE 121");
    expect(names[1]).toHaveAccessibleName("MATH 124");
    expect(norm(c[2])).toContain("Arts and Humanities");
    expect(occurrences(norm(c[2]), "Free elective")).toBe(0);
    expect(norm(c[3])).toBe("14");
  });

  it("AC-11 Winter 2027 row has No classes and individual slots in order", async () => {
    const { user } = await setupApp();
    await built(user);
    const c = cells(rows()[1]);
    expect(norm(c[0])).toBe("Winter 2027");
    expect(norm(c[1])).toContain("No classes");
    expect(within(c[1]).queryAllByRole("button")).toHaveLength(0);
    const slots = norm(c[2]);
    const aoi = "Areas of Inquiry (any of A&H, SSc, NSc)";
    expect(slots).toContain(aoi);
    expect(occurrences(slots, "Free elective")).toBe(2);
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
    expect(names[0]).toHaveAccessibleName("CSE 311");
    expect(norm(c[1])).not.toContain("No classes");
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
    expect(t).toContain("Try more credits per quarter or a later graduation date.");
    expect(within(alert).getByRole("button", { name: "Raise max credits to 18" })).toBeInTheDocument();
    expect(within(alert).getByRole("button", { name: "Graduate one quarter later" })).toBeInTheDocument();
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

  it("AC-15 Raise max credits to 18 updates the field and re-submits", async () => {
    const { api, user } = await setupApp(infeasibleOpts);
    await user.click(ui.build());
    await user.click(await screen.findByRole("button", { name: "Raise max credits to 18" }));
    await waitFor(() => expect(api.bodies()).toHaveLength(2));
    expect(api.bodies()[1].max_credits).toBe(18);
    expect(ui.maxCredits()).toHaveValue(18);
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
      await user.click(await screen.findByRole("button", { name: "Graduate one quarter later" }));
      await waitFor(() => expect(api.bodies()).toHaveLength(2));
      expect(api.bodies()[1].graduate_by).toBe(expected);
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
  it("AC-28 button disabled while pending, double-click sends one request, re-enabled after", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupApp({ plan: () => d.promise });
    await user.dblClick(ui.build());
    expect(ui.build()).toBeDisabled();
    expect(api.posts()).toHaveLength(1);
    d.resolve(okJson(feasible(PLAN_A)));
    await screen.findByRole("heading", { level: 2, name: "Your plan" });
    expect(ui.build()).toBeEnabled();
    expect(api.posts()).toHaveLength(1);
  });

  it("AC-28 a new submission clears the previous result before the response arrives", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupApp({
      plan: (_b, i) => (i === 0 ? okJson(feasible(PLAN_A)) : d.promise),
    });
    await built(user);
    expect(screen.getByRole("table")).toBeInTheDocument();
    await user.click(ui.build());
    await waitFor(() => expect(api.posts()).toHaveLength(2));
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByRole("heading", { level: 2, name: "Your plan" })).toBeNull();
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

  it("AC-30 Raise is hidden at max 20", async () => {
    const { user } = await setupApp(opts);
    setNum(ui.maxCredits(), 20);
    await user.click(ui.build());
    await screen.findByRole("heading", { level: 2, name: "This plan doesn't fit" });
    expect(screen.queryByRole("button", { name: /Raise max credits/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Graduate one quarter later" })).toBeInTheDocument();
  });

  it.each([
    [19, 20],
    [18, 20],
    [17, 20],
    [16, 19],
  ])("AC-30 max %i offers Raise max credits to %i", async (cur, target) => {
    const { user } = await setupApp(opts);
    setNum(ui.maxCredits(), cur);
    await user.click(ui.build());
    expect(
      await screen.findByRole("button", { name: `Raise max credits to ${target}` }),
    ).toBeInTheDocument();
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
