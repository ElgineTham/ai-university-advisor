/** specs/website-redesign.md, section 6: AC-6, AC-11, AC-12, AC-15, AC-16, AC-20. */
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, groupButton, norm, openGroup, screen, setNum, ui, within } from "./helpers";
import {
  BASIC, FIX_FIELD, NETWORK, UPDATES, build, button, defaultBody, fake, held, invalid,
  maybeButton, noFit, noTable, okPlan, pickCourse, planOf, planned, press, rejected, resultsText,
  select, sentence, serverError, setSlider, setValue, slider, start, switchMajor, tab, tick, rows, doesntFit, itSendsAt400,
} from "./redesign";

const limits = (api: { bodies: () => any[] }) => api.bodies().map((b) => b.max_credits);
const OTHER = planOf([["AU2026", ["CSE 311"]]]);
const THIRD = planOf([["AU2026", ["CSE 332"]]]);
const has = (id: string) => screen.queryByRole("button", { name: new RegExp(`^${id}\\b`) });
const updating = () =>
  screen.queryAllByRole("status").filter((s) => norm(s).includes("Updating…"));
const noUpdating = () => expect(screen.queryByText(/Updating…/)).toBeNull();

itSendsAt400();

describe("AC-6 when a change is sent", () => {
  const changes: [string, () => void, object][] = [
    ["the slider", () => setSlider(16), { max_credits: 16 }],
    ["summer", () => fireEvent.click(ui.summer()), { include_summer: true }],
    ["start quarter", () => setValue(ui.startQ(), "WI"), { start: "WI2026" }],
    ["start year", () => setValue(ui.startY(), "2027"), { start: "AU2027" }],
    ["graduation quarter", () => setValue(ui.gradQ(), "AU"), { graduate_by: "AU2030" }],
    ["graduation year", () => setValue(ui.gradY(), "2031"), { graduate_by: "SP2031" }],
    ["a course added", () => pickCourse("CSE 121"), { completed: ["CSE 121"] }],
    ["total credits", () => setNum(ui.total(), 30), { completed_credits: { TOTAL: 30 } }],
    ["a starting question",
      () => setValue(select("Where are you starting in programming?"), "CSE 122"),
      { starting_points: { programming: "CSE 122" } }],
  ];

  it.each(changes)("AC-6 %s: one request, 400 ms later", async (_n, change, diff) => {
    const { api } = await planned();
    change();
    await tick(399);
    expect(api.posts()).toHaveLength(1);
    await tick(2);
    expect(api.bodies()).toHaveLength(2);
    expect(api.bodies()[1]).toEqual({ ...defaultBody("cs"), ...diff });
    await tick(5000);
    expect(api.posts()).toHaveLength(2);
  });

  it("AC-6 five quick changes send one request, 400 ms after the last", async () => {
    const { api } = await planned();
    for (const n of [16, 17, 18, 19, 14]) {
      setSlider(n);
      await tick(399);
    }
    expect(api.posts()).toHaveLength(1);
    await tick(2);
    expect(limits(api)).toEqual([15, 14]);
  });

  it("AC-6 changes to different fields are sent together", async () => {
    const { api } = await planned();
    setSlider(18);
    await tick(200);
    fireEvent.click(ui.summer());
    await tick(200);
    setValue(ui.gradY(), "2031");
    await tick(401);
    expect(api.bodies()).toHaveLength(2);
    expect(api.bodies()[1]).toEqual({
      ...defaultBody("cs"), max_credits: 18, include_summer: true, graduate_by: "SP2031",
    });
  });

  it.each([
    ["the slider", () => setSlider(18), () => setSlider(15)],
    ["summer", () => fireEvent.click(ui.summer()), () => fireEvent.click(ui.summer())],
    ["a select", () => setValue(ui.gradY(), "2031"), () => setValue(ui.gradY(), "2030")],
    ["the total", () => setNum(ui.total(), 30), () => setNum(ui.total(), "")],
    ["a course", () => pickCourse("CSE 121"), () => fireEvent.click(button("Remove CSE 121"))],
  ])("AC-6 changing %s back sends nothing", async (_n, change, undo) => {
    const { api } = await planned();
    change();
    await tick(200);
    undo();
    await tick(2000);
    expect(api.posts()).toHaveLength(1);
  });

  it("AC-6 removing and re-adding in another order is another body", async () => {
    const { api } = await start({ plan: () => okPlan(BASIC) });
    pickCourse("CSE 121");
    pickCourse("CSE 122");
    fake();
    await build();
    openGroup("What you've finished");
    fireEvent.click(button("Remove CSE 121"));
    pickCourse("CSE 121");
    await tick(400);
    expect(api.bodies()[1].completed).toEqual(["CSE 122", "CSE 121"]);
  });

  it("AC-6 things that don't change the body send nothing", async () => {
    const { api } = await start({ plan: () => okPlan(BASIC) });
    setValue(ui.startQ(), "SU");
    fake();
    await build();
    fireEvent.click(ui.summer()); // include_summer is already true
    await tick(1000);
    openGroup("What you've finished");
    fireEvent.click(ui.advanced());
    setValue(ui.combo(), "CSE");
    openGroup("Where you start");
    openGroup("When");
    await tick(1000);
    fireEvent.click(tab("Chat"));
    fireEvent.click(tab("Plan"));
    await tick(1000);
    expect(api.posts()).toHaveLength(1);
  });

  it("AC-6 nothing is sent before Build plan, however long", async () => {
    const { api } = await start({ plan: () => okPlan(BASIC) });
    fake();
    setSlider(18);
    fireEvent.click(ui.summer());
    pickCourse("CSE 121");
    await tick(5000);
    expect(api.posts()).toHaveLength(0);
  });

  it("AC-6 live updates also run after a first answer of doesn't fit", async () => {
    const { api } = await planned({ plan: (b) => (b.include_summer ? okPlan(BASIC) : noFit()) });
    await tick(2000);
    const n = api.posts().length;
    fireEvent.click(ui.summer());
    await tick(401);
    expect(api.posts()).toHaveLength(n + 1);
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(doesntFit()).toBeNull();
  });

  it("AC-6 the new plan replaces the old one", async () => {
    await planned({ plan: (_b, i) => okPlan(i === 0 ? BASIC : OTHER) });
    setSlider(16);
    await tick(401);
    expect(has("CSE 311")).not.toBeNull();
    expect(has("CSE 121")).toBeNull();
    expect(rows()).toHaveLength(1);
  });

  const enterIn = async (field: HTMLElement) => {
    vi.stubGlobal("jest", { advanceTimersByTime: (ms: number) => vi.advanceTimersByTime(ms) });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime, delay: null });
    field.focus();
    await user.keyboard("{Enter}");
    await tick();
  };

  it.each([
    ["the total", () => ui.total(), { TOTAL: 30 }],
    ["an Advanced field", () => {
      fireEvent.click(ui.advanced());
      return ui.area("Diversity");
    }, { DIV: 30 }],
  ])("section 6: Enter in %s sends at once, and only once", async (_n, field, credits) => {
    const { api } = await planned();
    const el = field();
    setNum(el, 30);
    await enterIn(el);
    expect(api.bodies()).toHaveLength(2);
    expect(api.bodies()[1].completed_credits).toEqual(credits);
    await tick(2000);
    expect(api.posts()).toHaveLength(2);
  });

  it("section 6: Enter without a change sends nothing", async () => {
    const { api } = await planned();
    await enterIn(ui.total());
    await tick(1000);
    expect(api.posts()).toHaveLength(1);
  });

  it("section 6: Enter in an invalid field sends nothing and shows the message", async () => {
    const { api } = await planned();
    const el = ui.total();
    setNum(el, 401);
    await enterIn(el);
    await tick(1000);
    expect(api.posts()).toHaveLength(1);
    expect(screen.getByText("Enter a whole number from 0 to 400.")).toBeInTheDocument();
  });
});

describe("AC-20 Updating…", () => {
  async function slow() {
    const h = held();
    const ctx = await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, okPlan(BASIC));
    setSlider(16);
    await tick(400);
    expect(ctx.api.posts()).toHaveLength(2);
    return { ...ctx, h };
  }

  it("AC-20 not before the request, not at 299 ms, shown at 301 ms, gone with the answer", async () => {
    const h = held();
    await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, okPlan(BASIC));
    setSlider(16);
    await tick(399);
    noUpdating();
    await tick(1); // the request goes out
    await tick(298);
    noUpdating();
    await tick(4);
    expect(updating()).toHaveLength(1);
    // the last plan stays visible and usable
    expect(has("CSE 121")).toBeEnabled();
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeEnabled();
    expect(slider()).toBeEnabled();
    await tick(5000);
    expect(updating()).toHaveLength(1);
    await h.answer(1, okPlan(OTHER));
    noUpdating();
    expect(has("CSE 311")).not.toBeNull();
  });

  it.each([0, 100, 299])("AC-20 an answer after %i ms never shows it", async (ms) => {
    const { h } = await slow();
    await tick(ms);
    await h.answer(1, okPlan(OTHER));
    noUpdating();
    await tick(1000);
    noUpdating();
  });

  it.each([
    ["an error", serverError],
    ["doesn't fit", noFit],
    ["a rejection", rejected],
  ])("AC-20 goes after %s", async (_n, answer) => {
    const { h } = await slow();
    await tick(301);
    expect(updating()).toHaveLength(1);
    await h.answer(1, answer());
    noUpdating();
  });

  it("AC-20 an older answer doesn't end the waiting for the newest", async () => {
    const { h } = await slow();
    await tick(301);
    setSlider(17);
    await tick(401);
    await h.answer(1, okPlan(OTHER));
    await tick(400);
    expect(updating()).toHaveLength(1);
    await h.answer(2, okPlan(THIRD));
    noUpdating();
  });
});

describe("AC-11 an invalid field after the first plan", () => {
  const RANGE = "Enter a whole number from 0 to 400.";
  const SUM = "Credits earned elsewhere must be at least the sum of the per-area credits.";

  it.each(["401", "-1", "2.5"])("AC-11 total %s: message, no request, plan stays", async (v) => {
    const { api } = await planned();
    setNum(ui.total(), v);
    await tick(1000);
    expect(api.posts()).toHaveLength(1);
    expect(screen.getByText(RANGE)).toBeVisible();
    expect(ui.total()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText(FIX_FIELD)).toBeInTheDocument();
    expect(has("CSE 121")).not.toBeNull();
  });

  it("AC-11 fixing it sends one request and removes both texts", async () => {
    const { api } = await planned();
    setNum(ui.total(), 401);
    await tick(1000);
    setNum(ui.total(), 40);
    await tick(399);
    expect(api.posts()).toHaveLength(1);
    await tick(2);
    expect(api.bodies()).toHaveLength(2);
    expect(api.bodies()[1].completed_credits).toEqual({ TOTAL: 40 });
    expect(screen.queryByText(RANGE)).toBeNull();
    expect(screen.queryByText(FIX_FIELD)).toBeNull();
    await tick(2000);
    expect(api.posts()).toHaveLength(2);
  });

  it("AC-11 fixing it back to the last request's value sends nothing", async () => {
    const { api } = await planned();
    setNum(ui.total(), 401);
    await tick(1000);
    setNum(ui.total(), "");
    await tick(1000);
    expect(api.posts()).toHaveLength(1);
    expect(screen.queryByText(FIX_FIELD)).toBeNull();
  });

  it("AC-11 another valid change while a field is invalid sends nothing", async () => {
    const { api } = await planned();
    setNum(ui.total(), 401);
    setSlider(18);
    fireEvent.click(ui.summer());
    await tick(1000);
    expect(api.posts()).toHaveLength(1);
    setNum(ui.total(), 400);
    await tick(401);
    expect(api.bodies()[1]).toEqual({
      ...defaultBody("cs"), max_credits: 18, include_summer: true,
      completed_credits: { TOTAL: 400 },
    });
  });

  it("AC-11 invalid right after a valid change: the waiting update is not sent", async () => {
    const { api } = await planned();
    setSlider(18);
    await tick(200);
    setNum(ui.total(), 401);
    await tick(1000);
    expect(api.posts()).toHaveLength(1);
  });

  it("AC-11 total below the areas' sum", async () => {
    const { api } = await planned();
    fireEvent.click(ui.advanced());
    setNum(ui.area("Diversity"), 10);
    await tick(401);
    setNum(ui.total(), 9);
    await tick(1000);
    expect(api.posts()).toHaveLength(2);
    expect(screen.getByText(SUM)).toBeVisible();
    expect(screen.getByText(FIX_FIELD)).toBeInTheDocument();
    setNum(ui.total(), 10);
    await tick(401);
    expect(api.bodies()[2].completed_credits).toEqual({ TOTAL: 10, DIV: 10 });
  });

  it("section 6: a group with an invalid field stays open after the first answer", async () => {
    const h = held();
    await start({ plan: h.plan });
    fake();
    await build();
    openGroup("What you've finished");
    setNum(ui.total(), 401);
    await h.answer(0, okPlan(BASIC));
    expect(groupButton("What you've finished")).toHaveAttribute("aria-expanded", "true");
    expect(groupButton("When")).toHaveAttribute("aria-expanded", "false");
  });

  // "What you've finished" is the only group with fields that can be invalid: "When" and
  // "Where you start" hold selects only (a wrong date order is a server error).
  const FINISHED = "What you've finished";
  const section = () => screen.getByRole("form", { name: "Plan settings" });
  const needsFix = () => within(section()).queryAllByText("Needs a fix");
  const invalids: [string, () => void, () => void, string][] = [
    ["the total", () => setNum(ui.total(), 401), () => setNum(ui.total(), 40),
      "40 other credits"],
    ["an area field under Advanced", () => {
      fireEvent.click(ui.advanced());
      setNum(ui.area("Diversity"), 401);
    }, () => setNum(ui.area("Diversity"), 10), "10 other credits"],
    ["a total below the areas' sum", () => {
      fireEvent.click(ui.advanced());
      setNum(ui.area("Diversity"), 10);
      setNum(ui.total(), 9);
    }, () => setNum(ui.total(), 10), "10 other credits"],
  ];

  it.each(invalids)(
    "AC-11 %s: the group is open, may be closed, says Needs a fix until fixed",
    async (_n, spoil, fix, fixed) => {
      await planned();
      spoil();
      await tick(500);
      expect(groupButton(FINISHED)).toHaveAttribute("aria-expanded", "true");
      expect(needsFix()).toHaveLength(0); // open groups show no summary
      openGroup("When"); // closes it
      await tick(1000);
      expect(groupButton(FINISHED)).toHaveAttribute("aria-expanded", "false");
      expect(groupButton("When")).toHaveAttribute("aria-expanded", "true");
      expect(needsFix()).toHaveLength(1);
      expect(needsFix()[0]).toBeVisible();
      expect(norm(section())).not.toMatch(/other credits?\b(?! already)|Nothing yet/);
      expect(screen.getByText(FIX_FIELD)).toBeInTheDocument();
      openGroup(FINISHED);
      fix();
      await tick(500);
      openGroup("When");
      expect(needsFix()).toHaveLength(0);
      expect(within(section()).getByText(fixed)).toBeVisible();
    },
  );

  it("AC-11 closed by its own button: it stays closed and says Needs a fix", async () => {
    const { api } = await planned();
    setNum(ui.total(), 401);
    fireEvent.click(groupButton(FINISHED)!);
    await tick(1000);
    expect(groupButton(FINISHED)).toHaveAttribute("aria-expanded", "false");
    expect(needsFix()).toHaveLength(1);
    expect(api.posts()).toHaveLength(1);
  });

  it("AC-11 a valid group never says Needs a fix", async () => {
    await planned();
    setNum(ui.total(), 40);
    openGroup("When");
    await tick(1000);
    expect(needsFix()).toHaveLength(0);
  });

  it.each([
    ["the total", () => setNum(ui.total(), 401)],
    ["an Advanced field", () => {
      fireEvent.click(ui.advanced());
      setNum(ui.area("Diversity"), 401);
    }],
  ])("AC-11 Build plan with %s invalid in a closed group opens it", async (_n, spoil) => {
    const { api } = await start({ plan: () => okPlan(BASIC) });
    spoil();
    openGroup("When");
    fake();
    await build();
    await tick(500);
    expect(groupButton("What you've finished")).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(RANGE)).toBeVisible();
    expect(api.posts()).toHaveLength(0);
    expect(ui.build()).toBeInTheDocument();
    expect(screen.queryByText(FIX_FIELD)).toBeNull();
  });
});

describe("AC-12 a failed request", () => {
  const failures: [string, () => Response | Promise<Response>, string][] = [
    ["network", rejected, NETWORK],
    ["500", serverError, "Something went wrong (HTTP 500)."],
    ["422", () => invalid("no such quarter"), "no such quarter"],
  ];

  it.each(failures)("AC-12 %s on an update: plan stays, message, Try again", async (_n, fail, msg) => {
    const { api } = await planned({ plan: (_b, i) => (i === 1 ? fail() : okPlan(BASIC)) });
    setSlider(16);
    await tick(401);
    expect(resultsText()).toContain(msg);
    expect(has("CSE 121")).toBeEnabled();
    expect(button("Try again")).toBeEnabled();
    await tick(5000);
    expect(api.posts()).toHaveLength(2);
    await press("Try again");
    expect(limits(api)).toEqual([15, 16, 16]);
    expect(resultsText()).not.toContain(msg);
    expect(maybeButton("Try again")).toBeNull();
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it("AC-12 Try again sends the current form at once, and no second request follows", async () => {
    const { api } = await planned({ plan: (_b, i) => (i === 1 ? serverError() : okPlan(BASIC)) });
    setSlider(16);
    await tick(401);
    setSlider(19);
    fireEvent.click(button("Try again"));
    await tick();
    expect(limits(api)).toEqual([15, 16, 19]);
    await tick(2000);
    expect(api.posts()).toHaveLength(3);
  });

  it("AC-12 Try again can fail again", async () => {
    const { api } = await planned({ plan: (_b, i) => (i > 0 ? serverError() : okPlan(BASIC)) });
    setSlider(16);
    await tick(401);
    await press("Try again");
    expect(limits(api)).toEqual([15, 16, 16]);
    expect(button("Try again")).toBeEnabled();
    expect(has("CSE 121")).not.toBeNull();
  });

  it("AC-12 the next change sends again and clears the error", async () => {
    const { api } = await planned({ plan: (_b, i) => (i === 1 ? serverError() : okPlan(BASIC)) });
    setSlider(16);
    await tick(401);
    setSlider(17);
    await tick(401);
    expect(limits(api)).toEqual([15, 16, 17]);
    expect(maybeButton("Try again")).toBeNull();
    expect(resultsText()).not.toContain("HTTP 500");
  });

  it("AC-12 back to the last good form after a failure sends it (the last request differs)", async () => {
    const { api } = await planned({ plan: (_b, i) => (i === 1 ? serverError() : okPlan(BASIC)) });
    setSlider(16);
    await tick(401);
    setSlider(15);
    await tick(401);
    expect(limits(api)).toEqual([15, 16, 15]);
    expect(maybeButton("Try again")).toBeNull();
  });

  it.each(failures)("AC-12 %s on the first request: the error, Build plan stays", async (_n, fail, msg) => {
    const { api } = await planned({ plan: () => fail() });
    expect(within(ui.results()).getByRole("alert")).toHaveTextContent(msg);
    expect(ui.build()).toBeEnabled();
    expect(noTable()).toBe(true);
    expect(screen.queryByText(UPDATES)).toBeNull();
    expect(api.posts()).toHaveLength(1);
  });
});

describe("AC-15 only the newest request counts", () => {
  async function race() {
    const h = held();
    const ctx = await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, okPlan(BASIC));
    setSlider(16);
    await tick(401);
    setSlider(17);
    await tick(401);
    expect(limits(ctx.api)).toEqual([15, 16, 17]);
    return { ...ctx, h };
  }
  const late: [string, () => Response | Promise<Response>][] = [
    ["a plan", () => okPlan(OTHER)],
    ["doesn't fit", noFit],
    ["a 500", serverError],
    ["a 422", () => invalid("late message")],
    ["a rejection", rejected],
  ];
  const onlyB = () => {
    expect(has("CSE 332")).not.toBeNull();
    expect(has("CSE 311")).toBeNull();
    expect(doesntFit()).toBeNull();
    expect(maybeButton("Try again")).toBeNull();
    expect(resultsText()).not.toMatch(/late message|HTTP 500|Can't reach/);
    noUpdating();
  };

  it.each(late)("AC-15 B answers, then A answers late with %s: B stays", async (_n, a) => {
    const { h, api } = await race();
    await h.answer(2, okPlan(THIRD));
    const was = sentence();
    await h.answer(1, a());
    await tick(2000);
    onlyB();
    expect(sentence()).toBe(was);
    expect(api.posts()).toHaveLength(3); // no search for the old body
  });

  it.each(late)("AC-15 A answers with %s while B is pending: nothing of it appears", async (_n, a) => {
    const { h, api } = await race();
    await h.answer(1, a());
    await tick(1000);
    expect(has("CSE 121")).not.toBeNull();
    expect(has("CSE 311")).toBeNull();
    expect(doesntFit()).toBeNull();
    expect(maybeButton("Try again")).toBeNull();
    expect(api.posts()).toHaveLength(3);
    await h.answer(2, okPlan(THIRD));
    onlyB();
  });

  it("AC-15 B says doesn't fit, a late plan from A is ignored", async () => {
    const { h } = await race();
    await h.answer(2, noFit());
    await h.answer(1, okPlan(OTHER));
    expect(doesntFit()).not.toBeNull();
    expect(noTable()).toBe(true);
  });

  it("AC-15 B fails, a late plan from A is ignored", async () => {
    const { h } = await race();
    await h.answer(2, serverError());
    await h.answer(1, okPlan(OTHER));
    expect(has("CSE 311")).toBeNull();
    expect(button("Try again")).toBeEnabled();
  });

  /** 16 is sent and unanswered; 17 is waiting its 400 ms. */
  async function waiting() {
    const h = held();
    const ctx = await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, okPlan(BASIC));
    setSlider(16);
    await tick(401);
    setSlider(17);
    await tick(100);
    expect(limits(ctx.api)).toEqual([15, 16]);
    return { ...ctx, h };
  }

  it("section 6: an older plan arriving during the 400 ms wait is shown", async () => {
    const { h, api } = await waiting();
    await h.answer(1, okPlan(OTHER));
    expect(has("CSE 311")).not.toBeNull();
    expect(has("CSE 121")).toBeNull();
    expect(slider()).toHaveValue("17");
    expect(limits(api)).toEqual([15, 16]);
    await tick(301);
    expect(limits(api)).toEqual([15, 16, 17]);
    await h.answer(2, okPlan(THIRD));
    expect(has("CSE 332")).not.toBeNull();
  });

  it("section 6: an older error arriving during the 400 ms wait is shown", async () => {
    const { h, api } = await waiting();
    await h.answer(1, serverError());
    expect(resultsText()).toContain("Something went wrong (HTTP 500).");
    expect(has("CSE 121")).not.toBeNull();
    await tick(301);
    expect(limits(api)).toEqual([15, 16, 17]);
    await h.answer(2, okPlan(THIRD));
    expect(resultsText()).not.toContain("HTTP 500");
  });

  it("section 6: an older doesn't-fit arriving during the 400 ms wait is shown", async () => {
    const { h, api } = await waiting();
    await h.answer(1, noFit());
    expect(doesntFit()).not.toBeNull();
    await tick(301);
    expect(api.bodies().at(-1)).toEqual({ ...defaultBody("cs"), max_credits: 17 });
  });

  it("AC-15 A pending, the form changed back: the old body is sent again and A is ignored", async () => {
    const h = held();
    const { api } = await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, okPlan(BASIC));
    setSlider(16);
    await tick(401);
    setSlider(15);
    await tick(401);
    expect(limits(api)).toEqual([15, 16, 15]);
    await h.answer(2, okPlan(BASIC));
    await h.answer(1, okPlan(OTHER));
    expect(has("CSE 121")).not.toBeNull();
    expect(has("CSE 311")).toBeNull();
  });
});

describe("AC-16 leaving the section or switching majors", () => {
  it("AC-16 leaving cancels the waiting update; coming back sends it", async () => {
    const { api } = await planned();
    setSlider(16);
    await tick(200);
    fireEvent.click(tab("Chat"));
    await tick(5000);
    expect(api.posts()).toHaveLength(1);
    fireEvent.click(tab("Plan"));
    await tick(401);
    expect(limits(api)).toEqual([15, 16]);
    await tick(2000);
    expect(api.posts()).toHaveLength(2);
  });

  it("AC-16 coming back sends nothing when the form is back to the last request", async () => {
    const { api } = await planned();
    setSlider(16);
    fireEvent.click(tab("Chat"));
    await tick(1000);
    fireEvent.click(tab("Plan"));
    setSlider(15);
    await tick(2000);
    expect(api.posts()).toHaveLength(1);
  });

  it("AC-16 coming back without a change sends nothing", async () => {
    const { api } = await planned();
    fireEvent.click(tab("Chat"));
    fireEvent.click(tab("Plan"));
    await tick(2000);
    expect(api.posts()).toHaveLength(1);
  });

  it("AC-16 a request already sent still shows its plan after coming back", async () => {
    const h = held();
    await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, okPlan(BASIC));
    setSlider(16);
    await tick(401);
    fireEvent.click(tab("Chat"));
    await h.answer(1, okPlan(OTHER));
    fireEvent.click(tab("Plan"));
    await tick(1000);
    expect(has("CSE 311")).not.toBeNull();
  });

  it("AC-16 switching right after a change sends nothing for either major", async () => {
    const { api } = await planned();
    setSlider(16);
    await tick(399);
    await switchMajor("hcde");
    await tick(5000);
    expect(api.posts()).toHaveLength(1);
    expect(noTable()).toBe(true);
    expect(ui.build()).toBeEnabled();
    expect(screen.queryByText(UPDATES)).toBeNull();
    expect(slider()).toHaveValue("15");
  });

  it.each([
    ["a plan", () => okPlan(OTHER)],
    ["doesn't fit", noFit],
    ["an error", serverError],
  ])("AC-16 switching with an update in flight: %s never appears", async (_n, answer) => {
    const h = held();
    const { api } = await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, okPlan(BASIC));
    setSlider(16);
    await tick(401);
    await switchMajor("hcde");
    await h.answer(1, answer());
    await tick(2000);
    expect(noTable()).toBe(true);
    expect(doesntFit()).toBeNull();
    expect(maybeButton("Try again")).toBeNull();
    noUpdating();
    expect(api.posts()).toHaveLength(2);
    await build();
    expect(api.bodies()[2]).toEqual(defaultBody("hcde"));
  });

  it("AC-16 Cancel keeps the change, which is then sent for the same major", async () => {
    const { api } = await planned();
    setSlider(16);
    await switchMajor("hcde", "Cancel");
    await tick(1000);
    expect(api.bodies()).toHaveLength(2);
    expect(api.bodies()[1]).toEqual({ ...defaultBody("cs"), max_credits: 16 });
  });
});
