/** specs/website-redesign.md, section 8: AC-8, AC-8a, AC-13, AC-15, AC-16, AC-19. */
import { describe, expect, it } from "vitest";
import { fireEvent, groupButton, norm, screen, setNum, ui, within } from "./helpers";
import {
  BASIC, CHECKING, FALLBACK, NONE_TO_20, build, button, defaultBody, fake, fitsWith,
  held, invalid, maybeButton, noFit, noTable, okPlan, planOf, planned, press, rejected,
  resultsText, select, sentence, serverError, setSlider, setValue, slider, start, switchMajor,
  tick, doesntFit, says, autoUsed, BUILDING, politeRegions, allMarks, type StartOpts, itSendsAt400,
} from "./redesign";

const limits = (api: { bodies: () => any[] }) => api.bodies().map((b) => b.max_credits);
const upTo = (a: number, b: number) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
const has = (id: string) => screen.queryByRole("button", { name: new RegExp(`^${id}\\b`) });
const OTHER = planOf([["AU2026", ["CSE 311"]]]);
const useButton = () => screen.queryByRole("button", { name: /^Use \d+ credits$/ });
const fitsAt = (n: number, plan: object = BASIC) => (b: any) =>
  b.max_credits >= n ? okPlan(plan) : noFit();

/** Build with the slider moved and set back to 15, so the found limit isn't used by itself. */
async function movedBuild(opts: StartOpts) {
  const ctx = await start(opts);
  fake();
  setSlider(14);
  setSlider(15);
  await build();
  return ctx;
}

const autoLine = () => screen.queryByText(/so this plan uses up to/);
const buildButton = () => maybeButton("Build plan");

itSendsAt400();

describe("AC-8a the first plan is shown right away", () => {
  it.each([16, 18, 20])("AC-8a doesn't fit at 15, fits at %i: that plan, the sentence, no click", async (n) => {
    const { api } = await planned({ plan: fitsAt(n) });
    await tick(5000);
    expect(api.bodies()).toEqual(upTo(15, n).map((c) => ({ ...defaultBody("cs"), max_credits: c })));
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(slider()).toHaveValue(String(n));
    expect(says(autoUsed(15, n))).toBe(true);
    expect(politeRegions().some((r) => norm(r).includes(autoUsed(15, n)))).toBe(true);
    expect(sentence()).toBeNull();
    expect(allMarks()).toEqual({});
    expect(doesntFit()).toBeNull();
    expect(useButton()).toBeNull();
    expect(says(CHECKING)).toBe(false);
    expect(buildButton()).toBeNull();
  });

  it("AC-8a while it searches: only Checking, Build plan and the open group stay", async () => {
    const h = held();
    await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, noFit());
    expect(says(CHECKING)).toBe(true);
    expect(doesntFit()).toBeNull();
    expect(useButton()).toBeNull();
    expect(noTable()).toBe(true);
    expect(buildButton()).not.toBeNull();
    expect(groupButton("When")).toHaveAttribute("aria-expanded", "true");
    await h.answer(1, okPlan(BASIC));
    expect(buildButton()).toBeNull();
    expect(groupButton("When")).toHaveAttribute("aria-expanded", "false");
  });

  it("AC-8a the sentence stays while the next request waits and goes with its answer", async () => {
    const h = held();
    await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, noFit());
    await h.answer(1, okPlan(BASIC));
    fireEvent.click(ui.summer());
    await tick(401);
    expect(says(autoUsed(15, 16))).toBe(true);
    await h.answer(2, okPlan(BASIC));
    expect(autoLine()).toBeNull();
    expect(sentence()).toBe("Same plan as before.");
  });

  it("AC-8a nothing up to 20 fits: the usual view", async () => {
    const { api } = await planned({ plan: noFit });
    await tick(5000);
    expect(limits(api)).toEqual(upTo(15, 20));
    expect(doesntFit()).not.toBeNull();
    expect(says(NONE_TO_20)).toBe(true);
    expect(autoLine()).toBeNull();
    expect(useButton()).toBeNull();
    expect(noTable()).toBe(true);
    expect(buildButton()).toBeNull();
    expect(groupButton("When")).toHaveAttribute("aria-expanded", "false");
  });

  it("AC-8a a failed request: the usual view with the fallback sentence", async () => {
    const { api } = await planned({ plan: (_b, i) => (i === 2 ? serverError() : noFit()) });
    await tick(5000);
    expect(limits(api)).toEqual([15, 16, 17]);
    expect(doesntFit()).not.toBeNull();
    expect(says(FALLBACK)).toBe(true);
    expect(autoLine()).toBeNull();
    expect(buildButton()).toBeNull();
    expect(groupButton("When")).toHaveAttribute("aria-expanded", "false");
  });

  async function inSearch() {
    const h = held();
    const ctx = await start({ plan: h.plan });
    fake();
    await build();
    await h.answer(0, noFit());
    return { ...ctx, h };
  }

  it("AC-8a a change during the search: Building your plan… until it is answered", async () => {
    const { api, h } = await inSearch();
    fireEvent.click(ui.summer());
    await tick(100);
    expect(says(BUILDING)).toBe(true);
    expect(buildButton()).not.toBeNull();
    await tick(301);
    expect(says(BUILDING)).toBe(true);
    expect(buildButton()).not.toBeNull();
    await h.answer(2, okPlan(BASIC));
    expect(says(BUILDING)).toBe(false);
    expect(buildButton()).toBeNull();
    expect(autoLine()).toBeNull();
    expect(slider()).toHaveValue("15");
    expect(api.bodies()[2]).toEqual({ ...defaultBody("cs"), include_summer: true });
  });

  it("AC-8a the slider moved during the search: a normal update, nothing used by itself", async () => {
    const { api, h } = await inSearch();
    setSlider(12);
    await tick(401);
    await h.answer(1, okPlan(OTHER));
    expect(noTable()).toBe(true);
    await h.answer(2, noFit());
    await h.answer(3, okPlan(BASIC));
    expect(limits(api)).toEqual([15, 16, 12, 13]);
    expect(says(fitsWith(13))).toBe(true);
    expect(useButton()).not.toBeNull();
    expect(autoLine()).toBeNull();
    expect(noTable()).toBe(true);
    expect(slider()).toHaveValue("12");
  });

  it("AC-8a the changed request fails: the usual view with the error and Try again", async () => {
    const { h } = await inSearch();
    fireEvent.click(ui.summer());
    await tick(401);
    await h.answer(2, serverError());
    expect(doesntFit()).not.toBeNull();
    expect(says("Something went wrong (HTTP 500).")).toBe(true);
    expect(maybeButton("Try again")).not.toBeNull();
    expect(autoLine()).toBeNull();
    expect(says(BUILDING)).toBe(false);
  });

  it("AC-8a the slider moved before, and back to 15: the button, not the plan", async () => {
    await movedBuild({ plan: fitsAt(16) });
    await tick(2000);
    expect(says(fitsWith(16))).toBe(true);
    expect(useButton()).not.toBeNull();
    expect(autoLine()).toBeNull();
    expect(noTable()).toBe(true);
    expect(slider()).toHaveValue("15");
  });

  it("AC-8a a change while the very first request is unanswered ends the automatic step", async () => {
    const h = held();
    const { api } = await start({ plan: h.plan });
    fake();
    await build();
    fireEvent.click(ui.summer());
    await tick(1000);
    await h.answer(0, noFit()); // the answer to the form as it was
    await tick(401);
    expect(api.bodies().at(-1)).toEqual({ ...defaultBody("cs"), include_summer: true });
    await h.answer(h.calls.length - 1, noFit()); // the changed form
    await h.answer(h.calls.length - 1, okPlan(BASIC)); // the search for it, at 16
    expect(limits(api).at(-1)).toBe(16);
    expect(says(fitsWith(16))).toBe(true);
    expect(useButton()).not.toBeNull();
    expect(autoLine()).toBeNull();
    expect(noTable()).toBe(true);
    expect(slider()).toHaveValue("15");
  });

  it("AC-8a a later update that doesn't fit shows the button, not the plan", async () => {
    const { api } = await planned({
      plan: (b, i) => (i === 0 ? okPlan(BASIC) : fitsAt(18)(b)),
    });
    fireEvent.click(ui.summer());
    await tick(401);
    await tick(2000);
    expect(limits(api)).toEqual([15, 15, 16, 17, 18]);
    expect(api.bodies().map((b) => b.include_summer)).toEqual([false, true, true, true, true]);
    expect(says(fitsWith(18))).toBe(true);
    expect(useButton()).not.toBeNull();
    expect(autoLine()).toBeNull();
    expect(noTable()).toBe(true);
  });
});

describe("AC-8 the search for a limit that works", () => {
  it("AC-8 doesn't fit at 15, fits at 18: 16, 17, 18 and no more", async () => {
    const { api } = await movedBuild({ plan: fitsAt(18) });
    await tick(5000);
    expect(api.bodies()).toEqual(
      upTo(15, 18).map((n) => ({ ...defaultBody("cs"), max_credits: n })),
    );
    expect(doesntFit()).not.toBeNull();
    expect(says(fitsWith(18))).toBe(true);
    expect(resultsText()).toContain("CSE 332");
    expect(noTable()).toBe(true);
    expect(slider()).toHaveValue("15");
    expect(says(CHECKING)).toBe(false);
    expect(says(NONE_TO_20)).toBe(false);
    expect(maybeButton(/Raise max credits/)).toBeNull();
    expect(button("Graduate one quarter later")).toBeEnabled();
  });

  it("AC-8 Use 18 credits shows that plan without a request and sets the slider", async () => {
    const { api } = await movedBuild({ plan: fitsAt(18) });
    await press("Use 18 credits");
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(has("CSE 121")).not.toBeNull();
    expect(slider()).toHaveValue("18");
    expect(screen.getByText("Up to 18")).toBeInTheDocument();
    expect(doesntFit()).toBeNull();
    expect(says(fitsWith(18))).toBe(false);
    expect(useButton()).toBeNull();
    await tick(5000);
    expect(api.posts()).toHaveLength(4);
    expect(sentence()).toBeNull(); // there was no earlier plan
  });

  it("AC-8 after using it, changing back to 15 asks again", async () => {
    const { api } = await movedBuild({ plan: fitsAt(18) });
    await press("Use 18 credits");
    setSlider(15);
    await tick(401);
    expect(limits(api).slice(0, 5)).toEqual([15, 16, 17, 18, 15]);
    expect(doesntFit()).not.toBeNull();
    expect(noTable()).toBe(true);
  });

  it("AC-8 the search sends the whole form, not only the defaults", async () => {
    const { api } = await start({ search: "?major=biology", plan: fitsAt(12) });
    setSlider(10);
    fireEvent.click(ui.summer());
    setNum(ui.total(), 20);
    setValue(select("Which chemistry sequence do you want?"), "short");
    fake();
    await build();
    await tick(2000);
    const base = {
      ...defaultBody("biology"), include_summer: true,
      completed_credits: { TOTAL: 20 }, sequences: { chemistry: "short" },
    };
    expect(api.bodies()).toEqual([10, 11, 12].map((n) => ({ ...base, max_credits: n })));
    expect(says(fitsWith(12))).toBe(true);
  });

  it("AC-8 one request at a time, with Checking higher credit limits…", async () => {
    const h = held();
    const { api } = await start({ plan: h.plan });
    fake();
    setSlider(14);
    setSlider(15);
    await build();
    expect(says(CHECKING)).toBe(false);
    await h.answer(0, noFit());
    expect(says(CHECKING)).toBe(true);
    await tick(5000);
    expect(limits(api)).toEqual([15, 16]);
    expect(doesntFit()).not.toBeNull();
    await h.answer(1, noFit());
    expect(limits(api)).toEqual([15, 16, 17]);
    expect(says(CHECKING)).toBe(true);
    await h.answer(2, okPlan(BASIC));
    expect(limits(api)).toEqual([15, 16, 17]);
    expect(says(CHECKING)).toBe(false);
    expect(says(fitsWith(17))).toBe(true);
    expect(noTable()).toBe(true);
    await press("Use 17 credits");
    expect(api.posts()).toHaveLength(3);
    expect(slider()).toHaveValue("17");
  });

  it("AC-8 the earlier plan isn't shown, and Use compares with it", async () => {
    await planned({
      plan: (b) =>
        b.include_summer ? (b.max_credits >= 17 ? okPlan(OTHER) : noFit()) : okPlan(BASIC),
    });
    fireEvent.click(ui.summer());
    await tick(401);
    await tick(2000);
    expect(doesntFit()).not.toBeNull();
    expect(noTable()).toBe(true);
    expect(has("CSE 121")).toBeNull();
    expect(screen.queryByRole("button", { name: "Download CSV" })).toBeNull();
    expect(sentence()).toBeNull();
    await press("Use 17 credits");
    expect(has("CSE 311")).not.toBeNull();
    expect(sentence()).toBe("1 class added, 4 removed.");
  });

  it.each([1, 14, 18, 19])("AC-19 from %i the search goes one higher up to 20", async (from) => {
    const { api } = await start({ plan: noFit });
    setSlider(from);
    fake();
    await build();
    await tick(2000);
    expect(limits(api)).toEqual(upTo(from, 20));
    expect(says(NONE_TO_20)).toBe(true);
    expect(useButton()).toBeNull();
    expect(says(CHECKING)).toBe(false);
    expect(screen.queryByText(/^It fits/)).toBeNull();
  });

  it("AC-13 with the limit at 20 there is no search, and the same sentence", async () => {
    const { api } = await start({ plan: noFit });
    setSlider(20);
    fake();
    await build();
    await tick(2000);
    expect(api.posts()).toHaveLength(1);
    expect(says(NONE_TO_20)).toBe(true);
    expect(says(CHECKING)).toBe(false);
    expect(useButton()).toBeNull();
  });

  it("AC-13 found only at 20", async () => {
    await movedBuild({ plan: fitsAt(20) });
    await tick(2000);
    expect(says(fitsWith(20))).toBe(true);
    expect(says(NONE_TO_20)).toBe(false);
    await press("Use 20 credits");
    expect(slider()).toHaveValue("20");
  });

  it.each([
    ["rejected", rejected],
    ["a 500", serverError],
    ["a 422", () => invalid("bad")],
  ])("AC-13 a failed request during the search (%s) ends it", async (_n, fail) => {
    const { api } = await planned({ plan: (_b, i) => (i === 2 ? fail() : noFit()) });
    await tick(5000);
    expect(limits(api)).toEqual([15, 16, 17]);
    expect(says(FALLBACK)).toBe(true);
    expect(doesntFit()).not.toBeNull();
    expect(says(CHECKING)).toBe(false);
    expect(says(NONE_TO_20)).toBe(false);
    expect(useButton()).toBeNull();
    expect(button("Graduate one quarter later")).toBeEnabled();
  });

  it("section 8: Graduate one quarter later sends at once and can give a plan", async () => {
    const { api } = await planned({
      plan: (b) => (b.graduate_by === "AU2030" ? okPlan(BASIC) : noFit()),
    });
    await tick(2000);
    const n = api.posts().length;
    fireEvent.click(button("Graduate one quarter later"));
    await tick();
    expect(api.bodies()[n]).toEqual({ ...defaultBody("cs"), graduate_by: "AU2030" });
    expect(screen.getByRole("table")).toBeInTheDocument();
    await tick(2000);
    expect(api.posts()).toHaveLength(n + 1);
  });
});

describe.each([
  ["the first, automatic search", false],
  ["a search after the slider was moved", true],
])("AC-15, AC-16 changes and late answers during %s", (_kind, moved) => {
  /** The first answer doesn't fit; the request for 16 is pending. */
  async function searching() {
    const h = held();
    const ctx = await start({ plan: h.plan });
    fake();
    if (moved) {
      setSlider(14);
      setSlider(15);
    }
    await build();
    await h.answer(0, noFit());
    expect(limits(ctx.api)).toEqual([15, 16]);
    return { ...ctx, h };
  }
  const gone = () => {
    expect(screen.queryByText(/^It fits with/)).toBeNull();
    expect(useButton()).toBeNull();
    expect(says(NONE_TO_20)).toBe(false);
    expect(says(FALLBACK)).toBe(false);
  };
  const answers: [string, () => Response][] = [
    ["a plan", () => okPlan(OTHER)],
    ["doesn't fit", noFit],
    ["an error", serverError],
  ];

  it.each(answers)("AC-16 a change stops the search; %s before the new request is ignored", async (_n, a) => {
    const { h, api } = await searching();
    fireEvent.click(ui.summer());
    await tick(100);
    expect(says(CHECKING)).toBe(false);
    await h.answer(1, a());
    expect(api.posts()).toHaveLength(2);
    gone();
    expect(noTable()).toBe(true);
    await tick(301);
    expect(api.posts()).toHaveLength(3);
    expect(api.bodies()[2]).toEqual({ ...defaultBody("cs"), include_summer: true });
    await h.answer(2, okPlan(BASIC));
    expect(has("CSE 121")).not.toBeNull();
    expect(has("CSE 311")).toBeNull();
    gone();
  });

  it.each(answers)("AC-15 %s from the old search after the newer answer changes nothing", async (_n, a) => {
    const { h, api } = await searching();
    fireEvent.click(ui.summer());
    await tick(401);
    await h.answer(2, okPlan(BASIC));
    await h.answer(1, a());
    await tick(1000);
    expect(api.posts()).toHaveLength(3);
    expect(has("CSE 121")).not.toBeNull();
    expect(has("CSE 311")).toBeNull();
    expect(doesntFit()).toBeNull();
    expect(maybeButton("Try again")).toBeNull();
    gone();
  });

  it("section 6: undone within 400 ms, the search goes on and offers the button", async () => {
    const { h, api } = await searching();
    fireEvent.click(ui.summer());
    await tick(100);
    fireEvent.click(ui.summer());
    await tick(1000);
    // the limit being waited for (16) may be asked again; answer whatever is open, in order
    for (let i = 1; i < h.calls.length && i < 10; i++) {
      await h.answer(i, api.bodies()[i].max_credits >= 17 ? okPlan(BASIC) : noFit());
    }
    await tick(1000);
    const asked = limits(api);
    expect(asked.filter((n, i) => n !== asked[i - 1])).toEqual([15, 16, 17]);
    expect(asked.filter((n) => n === 16).length).toBeLessThanOrEqual(2);
    expect(asked.filter((n) => n !== 16)).toEqual([15, 17]);
    expect(api.bodies()).toEqual(asked.map((n) => ({ ...defaultBody("cs"), max_credits: n })));
    expect(says(fitsWith(17))).toBe(true);
    expect(useButton()).not.toBeNull();
    expect(autoLine()).toBeNull();
    expect(noTable()).toBe(true);
  });

  it("section 6: undone within 400 ms, the search still ends with the button, whatever it sends", async () => {
    const { h } = await searching();
    fireEvent.click(ui.summer());
    await tick(100);
    fireEvent.click(ui.summer());
    await tick(1000);
    await h.answer(h.calls.length - 1, okPlan(BASIC)); // the newest request, at 16
    expect(says(fitsWith(16))).toBe(true);
    expect(useButton()).not.toBeNull();
    expect(autoLine()).toBeNull();
    expect(noTable()).toBe(true);
  });

  it("AC-16 a new doesn't-fit starts a new search from the new limit", async () => {
    const { h, api } = await searching();
    setSlider(12);
    await tick(401);
    await h.answer(2, noFit());
    expect(limits(api)).toEqual([15, 16, 12, 13]);
    await h.answer(1, okPlan(OTHER));
    gone();
    await h.answer(3, okPlan(BASIC));
    expect(says(fitsWith(13))).toBe(true);
    expect(limits(api)).toEqual([15, 16, 12, 13]);
  });

  it("AC-16 an invalid field also stops the search", async () => {
    const { h, api } = await searching();
    setNum(ui.total(), 401);
    await tick(500);
    await h.answer(1, noFit());
    await tick(1000);
    expect(api.posts()).toHaveLength(2);
    gone();
    expect(says(CHECKING)).toBe(false);
  });

  if (moved) {
    it("AC-16 Graduate one quarter later during the search stops the old one", async () => {
      const { h, api } = await searching();
      await press("Graduate one quarter later");
      expect(api.bodies()[2]).toEqual({ ...defaultBody("cs"), graduate_by: "AU2030" });
      await h.answer(1, okPlan(OTHER));
      gone();
      expect(noTable()).toBe(true);
      await h.answer(2, okPlan(BASIC));
      expect(has("CSE 121")).not.toBeNull();
    });
  }

  it.each(answers.slice(0, 2))("AC-16 switching majors during the search: %s is ignored", async (_n, a) => {
    const { h, api } = await searching();
    await switchMajor("hcde");
    await h.answer(1, a());
    await tick(5000);
    expect(api.posts()).toHaveLength(2);
    expect(doesntFit()).toBeNull();
    expect(noTable()).toBe(true);
    gone();
    expect(ui.build()).toBeEnabled();
  });
});

describe("section 6: what is in the alert and what is announced politely", () => {
  /** `text` is in a polite live region and not in an alert. */
  function polite(text: string) {
    expect(politeRegions().some((r) => norm(r).includes(text)), `polite: ${text}`).toBe(true);
    for (const a of screen.queryAllByRole("alert")) expect(norm(a)).not.toContain(text);
  }
  function apart(name: string) {
    const b = button(name);
    expect(b.closest('[role="alert"], [aria-live], [role="status"]')).toBeNull();
  }
  function alertHolds() {
    const alert = screen.getByRole("alert");
    expect(within(alert).getByRole("heading")).toBe(doesntFit());
    expect(norm(alert)).toContain("Courses that didn't fit: CSE 332");
    expect(within(alert).queryAllByRole("button")).toHaveLength(0);
  }

  it("while searching and when found", async () => {
    const h = held();
    await start({ plan: h.plan });
    fake();
    setSlider(14);
    setSlider(15);
    await build();
    await h.answer(0, noFit());
    alertHolds();
    polite(CHECKING);
    await h.answer(1, okPlan(BASIC));
    alertHolds();
    polite(fitsWith(16));
    apart("Use 16 credits");
    apart("Graduate one quarter later");
  });

  it.each([
    ["nothing fits", noFit, NONE_TO_20],
    ["a failed request", serverError, FALLBACK],
  ])("%s", async (_n, next, text) => {
    await movedBuild({ plan: (_b, i) => (i === 0 ? noFit() : next()) });
    await tick(5000);
    alertHolds();
    polite(text);
    apart("Graduate one quarter later");
  });
});
