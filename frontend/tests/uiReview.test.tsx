/** specs/website-redesign.md, "Settled after the review": R1 to R12, and the harness's posted(). */
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  classButton, fireEvent, groupButton, norm, okJson, openGroup, posted, screen, setNum, ui, within,
} from "./helpers";
import {
  BASIC, BUILDING, CHECKING, FIX_FIELD, NONE_TO_20, build, button, defaultBody, fake, fitsWith,
  held, noFit, noTable, okPlan, planOf, planned, press, rejected, says, serverError,
  setSlider, setValue, slider, start, tick, titleOf, doesntFit, itSendsAt400, invalid,
} from "./redesign";

const limits = (api: { bodies: () => any[] }) => api.bodies().map((b) => b.max_credits);
const OTHER = planOf([["AU2026", ["CSE 311"]]]);
const RANGE = "Enter a whole number from 0 to 400.";
const SUM = "Credits earned elsewhere must be at least the sum of the per-area credits.";
const FINISHED = "What you've finished";
const summer = () => ({ ...defaultBody("cs"), include_summer: true });
const autoLine = () => screen.queryByText(/so this plan uses up to/);
const useButton = () => screen.queryByRole("button", { name: /^Use \d+ credits$/ });

async function enterIn(field: HTMLElement) {
  vi.stubGlobal("jest", { advanceTimersByTime: (ms: number) => vi.advanceTimersByTime(ms) });
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime, delay: null });
  field.focus();
  await user.keyboard("{Enter}");
  await tick();
}

/** Build plan pressed, nothing answered yet. */
async function asked() {
  const h = held();
  const ctx = await start({ plan: h.plan });
  fake();
  await build();
  return { ...ctx, h };
}

/** "Doesn't fit" with the button for 16, not an automatic plan. */
function offersTheButton() {
  expect(says(fitsWith(16))).toBe(true);
  expect(useButton()).not.toBeNull();
  expect(doesntFit()).not.toBeNull();
  expect(autoLine()).toBeNull();
  expect(noTable()).toBe(true);
  expect(slider()).toHaveValue("15");
}

itSendsAt400();

describe("R1 any change before the first answer ends the automatic plan", () => {
  const changes: [string, () => void, () => void][] = [
    ["summer ticked and unticked", () => fireEvent.click(ui.summer()),
      () => fireEvent.click(ui.summer())],
    ["the slider moved and back", () => setSlider(12), () => setSlider(15)],
    ["a select changed and back", () => setValue(ui.gradY(), "2031"),
      () => setValue(ui.gradY(), "2030")],
  ];
  /** One change that stays, and the body it makes. */
  const kept: [string, () => void, () => object][] = [
    ["summer ticked", () => fireEvent.click(ui.summer()), summer],
    ["the slider moved", () => setSlider(12), () => ({ ...defaultBody("cs"), max_credits: 12 })],
    ["a select changed", () => setValue(ui.gradY(), "2031"),
      () => ({ ...defaultBody("cs"), graduate_by: "SP2031" })],
  ];

  it.each(changes)("R1 AC-8a %s within 400 ms: the button", async (_n, change, undo) => {
    const { api, h } = await asked();
    change();
    await tick(200);
    undo();
    await tick(1000);
    expect(api.posts()).toHaveLength(1);
    await h.answer(0, noFit());
    expect(autoLine()).toBeNull();
    await h.answer(1, okPlan(BASIC));
    offersTheButton();
    expect(limits(api)).toEqual([15, 16]);
  });

  it.each(changes)("R1 AC-8a %s, the answer arriving before the undo: the button", async (_n, change, undo) => {
    const { api, h } = await asked();
    change();
    await tick(100);
    await h.answer(0, noFit());
    // nothing is searched for the old form
    expect(says(CHECKING)).toBe(false);
    expect(api.posts()).toHaveLength(1);
    undo();
    await tick(1000);
    expect(api.posts()).toHaveLength(2); // the search at 16, not a resend of the body
    await h.answer(1, okPlan(BASIC));
    offersTheButton();
    expect(limits(api)).toEqual([15, 16]);
  });

  it.each(kept)("R10 AC-8a %s, then the old answer: sent 400 ms after the answer, no search for the old form", async (_n, change, body) => {
    const { api, h } = await asked();
    change();
    await tick(100);
    await h.answer(0, noFit());
    // R10: the old "doesn't fit" may stand meanwhile, so only the search and its requests are checked
    expect(says(CHECKING)).toBe(false);
    expect(api.posts()).toHaveLength(1);
    expect(autoLine()).toBeNull();
    expect(noTable()).toBe(true);
    await tick(399);
    expect(api.posts(), "399 ms after the answer").toHaveLength(1);
    await tick(2);
    expect(api.bodies(), "401 ms after the answer").toEqual([defaultBody("cs"), body()]);
    expect(says(CHECKING)).toBe(false);
    await tick(2000);
    expect(api.posts()).toHaveLength(2);
  });

  // The other order. The answer comes before anything has changed, so the search at 16 has
  // already started (section 8); the change stops it and is sent 400 ms after itself.
  it.each(kept)("R10 AC-8a the answer first, then %s: sent 400 ms after the change, the search stops", async (_n, change, body) => {
    const { api, h } = await asked();
    await tick(1000);
    await h.answer(0, noFit());
    const search = { ...defaultBody("cs"), max_credits: 16 };
    expect(api.bodies()).toEqual([defaultBody("cs"), search]);
    await tick(100);
    change();
    await tick(399);
    expect(api.posts(), "399 ms after the change").toHaveLength(2);
    await tick(2);
    expect(api.bodies(), "401 ms after the change").toEqual([defaultBody("cs"), search, body()]);
    await h.answer(1, noFit()); // the old search: ignored, no 17
    await tick(2000);
    expect(api.posts()).toHaveLength(3);
    expect(says(CHECKING)).toBe(false);
  });

  it("R1 AC-8a summer ticked and Enter: the button for the changed form", async () => {
    const { api, h } = await asked();
    fireEvent.click(ui.summer());
    await enterIn(ui.total());
    expect(api.bodies()).toEqual([defaultBody("cs"), summer()]);
    await h.answer(0, noFit());
    expect(says(CHECKING)).toBe(false); // nothing for the old form
    expect(api.posts()).toHaveLength(2);
    await h.answer(1, noFit());
    await h.answer(2, okPlan(BASIC));
    offersTheButton();
    expect(api.bodies()[2]).toEqual({ ...summer(), max_credits: 16 });
    await tick(2000);
    expect(api.posts()).toHaveLength(3);
  });

  it("R1 AC-8a ticked, Enter, unticked and Enter (the first body again): the button", async () => {
    const { api, h } = await asked();
    fireEvent.click(ui.summer());
    await enterIn(ui.total());
    fireEvent.click(ui.summer());
    await enterIn(ui.total());
    expect(api.bodies()).toEqual([defaultBody("cs"), summer(), defaultBody("cs")]);
    await h.answer(0, noFit());
    await h.answer(1, noFit());
    await h.answer(2, noFit());
    expect(limits(api)).toEqual([15, 15, 15, 16]);
    await h.answer(3, okPlan(BASIC));
    offersTheButton();
  });

  it.each([
    ["a rejection", rejected],
    ["a 500", serverError],
    ["a 422", () => invalid("no")],
  ])("R1 AC-8a after a first try that failed with %s, the next Build plan is shown right away", async (_n, fail) => {
    const { api } = await planned({
      plan: (b, i) => (i === 0 ? fail() : b.max_credits >= 16 ? okPlan(BASIC) : noFit()),
    });
    await press("Build plan");
    await tick(2000);
    expect(limits(api)).toEqual([15, 15, 16]);
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(slider()).toHaveValue("16");
    expect(autoLine()).not.toBeNull();
    expect(useButton()).toBeNull();
  });

  it("R1 AC-8a a change during the failed first try doesn't count against the next one", async () => {
    const { api, h } = await asked();
    fireEvent.click(ui.summer());
    await tick(100);
    fireEvent.click(ui.summer());
    await h.answer(0, serverError());
    await tick(1000);
    await press("Build plan");
    await h.answer(1, noFit());
    expect(says(CHECKING)).toBe(true);
    await h.answer(2, okPlan(BASIC));
    expect(limits(api)).toEqual([15, 15, 16]);
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(autoLine()).not.toBeNull();
    expect(slider()).toHaveValue("16");
  });
});

// ---------- R2 focus ----------

/** The focus is somewhere real: not the page body, not gone, hidden or disabled. */
function focusIsThere() {
  const el = document.activeElement as HTMLElement | null;
  expect(el).not.toBeNull();
  expect(el, "the focus fell back to the page body").not.toBe(document.body);
  expect(el).not.toBe(document.documentElement);
  expect(el!.isConnected).toBe(true);
  expect(el!.closest("[hidden]")).toBeNull();
  expect(el).toBeEnabled();
}
type Heading = "Your plan" | "This plan doesn't fit";
function onHeading(name: Heading) {
  focusIsThere();
  const h = within(ui.results()).getByRole("heading", { name });
  expect(h.contains(document.activeElement), `focus on "${name}", it is on: ${norm(document.activeElement)}`)
    .toBe(true);
}
/** Gone with the answer: the results' heading. Still there: it may keep the focus. */
function keptOrHeading(el: HTMLElement, name: Heading) {
  focusIsThere();
  if (el.isConnected && document.activeElement === el) return;
  onHeading(name);
}
async function focusAndClick(el: HTMLElement) {
  el.focus();
  expect(el).toHaveFocus();
  fireEvent.click(el);
  await tick();
}

describe("R2 focus never falls back to the page body", () => {
  /** A first answer "doesn't fit" at 20: no plan yet. Later answers are held. */
  async function doesNotFit() {
    const h = held();
    const ctx = await start({ plan: h.plan });
    fake();
    setSlider(20); // no search
    await build();
    await h.answer(0, noFit());
    expect(says(NONE_TO_20)).toBe(true);
    return { ...ctx, h };
  }
  /** A first plan, then an update that doesn't fit at 20. */
  async function doesNotFitAfterAPlan() {
    const h = held();
    const ctx = await start({ plan: h.plan });
    fake();
    setSlider(20);
    await build();
    await h.answer(0, okPlan(BASIC));
    fireEvent.click(ui.summer());
    await tick(400);
    await h.answer(1, noFit());
    expect(doesntFit()).not.toBeNull();
    return { ...ctx, h };
  }

  describe.each([
    ["before any plan", doesNotFit],
    ["after a plan", doesNotFitAfterAPlan],
  ])("R2 Graduate one quarter later, %s", (_n, setup) => {
    it("R2 a plan: during the wait, then the plan's heading", async () => {
      const { api, h } = await setup();
      const n = api.posts().length;
      await focusAndClick(button("Graduate one quarter later"));
      expect(api.posts()).toHaveLength(n + 1);
      focusIsThere();
      await tick(1000);
      focusIsThere();
      await h.answer(n, okPlan(OTHER));
      onHeading("Your plan");
    });

    it("R2 doesn't fit again: during the wait and after", async () => {
      const { api, h } = await setup();
      const n = api.posts().length;
      const b = button("Graduate one quarter later");
      await focusAndClick(b);
      focusIsThere();
      await tick(1000);
      focusIsThere();
      await h.answer(n, noFit());
      keptOrHeading(b, "This plan doesn't fit");
    });

    it("R2 the request fails: during the wait and after", async () => {
      const { api, h } = await setup();
      const n = api.posts().length;
      await focusAndClick(button("Graduate one quarter later"));
      focusIsThere();
      await h.answer(n, serverError());
      focusIsThere();
    });
  });

  it.each(["before any plan", "after a plan"])("R2 Use 16 credits, %s: the plan's heading", async (when) => {
    const after = when === "after a plan";
    await start({
      plan: (b) =>
        after && !b.include_summer ? okPlan(BASIC) : b.max_credits >= 16 ? okPlan(OTHER) : noFit(),
    });
    fake();
    if (!after) {
      setSlider(14);
      setSlider(15);
    }
    await build();
    if (after) {
      fireEvent.click(ui.summer());
      await tick(401);
    }
    await tick(1000);
    await focusAndClick(button("Use 16 credits"));
    onHeading("Your plan");
    await tick(2000);
    onHeading("Your plan");
  });

  describe.each(["after a plan", "after doesn't fit", "before any answer to the changed form"])(
    "R2 Try again, %s",
    (when) => {
      /** A failed request with `Try again` on screen. */
      async function failed() {
        const h = held();
        const ctx = await start({ plan: h.plan });
        fake();
        if (when === "before any answer to the changed form") {
          await build();
          await h.answer(0, noFit());
          fireEvent.click(ui.summer());
          await tick(400);
          await h.answer(2, serverError());
        } else {
          setSlider(20);
          await build();
          await h.answer(0, when === "after a plan" ? okPlan(BASIC) : noFit());
          fireEvent.click(ui.summer());
          await tick(400);
          await h.answer(1, serverError());
        }
        return { ...ctx, h, n: ctx.api.posts().length };
      }

      it("R2 a plan: during the wait, then the plan's heading", async () => {
        const { api, h, n } = await failed();
        await focusAndClick(button("Try again"));
        expect(api.posts()).toHaveLength(n + 1);
        focusIsThere();
        await tick(1000);
        focusIsThere();
        await h.answer(n, okPlan(OTHER));
        expect(screen.getByRole("table")).toBeInTheDocument();
        onHeading("Your plan");
      });

      it("R2 doesn't fit: during the wait and after", async () => {
        const { h, n } = await failed();
        const b = button("Try again");
        await focusAndClick(b);
        focusIsThere();
        await tick(1000);
        focusIsThere();
        await h.answer(n, noFit());
        // while the first search goes on (at 15) there is no "doesn't fit" heading yet
        if (doesntFit()) keptOrHeading(b, "This plan doesn't fit");
        else focusIsThere();
      });

      it("R2 fails again: during the wait and after", async () => {
        const { h, n } = await failed();
        await focusAndClick(button("Try again"));
        focusIsThere();
        await h.answer(n, serverError());
        focusIsThere();
      });
    },
  );

  /** A plan with the focus on a class button, and an update in flight. */
  async function focusedClass() {
    const h = held();
    const ctx = await start({ plan: h.plan });
    fake();
    setSlider(19);
    await build();
    await h.answer(0, okPlan(BASIC));
    const el = classButton("CSE 122");
    el.focus();
    expect(el).toHaveFocus();
    setSlider(20); // fireEvent leaves the focus where it is
    await tick(400);
    expect(ctx.api.posts()).toHaveLength(2);
    expect(el).toHaveFocus(); // during the wait the button is still there
    await tick(1000);
    expect(el).toHaveFocus();
    return { ...ctx, h };
  }

  it.each([
    ["without the class", () => okPlan(OTHER), "Your plan" as const],
    ["with no quarters", () => okPlan(planOf([])), "Your plan" as const],
    ["that doesn't fit", () => noFit(), "This plan doesn't fit" as const],
  ])("R2 an update %s: focus goes to the results' heading", async (_n, answer, name) => {
    const { h } = await focusedClass();
    await h.answer(1, answer());
    onHeading(name);
  });

  it("R2 an update that moves the focused class to another quarter: never the body", async () => {
    const { h } = await focusedClass();
    await h.answer(1, okPlan(planOf([["AU2026", ["CSE 121"]], ["SP2027", ["CSE 122"]]])));
    focusIsThere();
  });

  it("R2 an update that keeps the class: the focus stays on it", async () => {
    const { h } = await focusedClass();
    await h.answer(1, okPlan(BASIC));
    expect(classButton("CSE 122")).toHaveFocus();
  });
});

// ---------- R3, R4, R5, R6: invalid fields ----------

const form = () => screen.getByRole("form", { name: "Plan settings" });
const needsFix = () => within(form()).queryAllByText("Needs a fix");
const invalidFields = () => Array.from(form().querySelectorAll('[aria-invalid="true"]'));
const expandedFinished = () => groupButton(FINISHED)!.getAttribute("aria-expanded");
const area = (label: string) => {
  const b = ui.advanced();
  if (b.getAttribute("aria-expanded") !== "true") fireEvent.click(b);
  return ui.area(label);
};
const closeGroup = () => {
  openGroup("When");
  expect(expandedFinished()).toBe("false");
};

interface Bad {
  name: string;
  isArea: boolean;
  spoil: () => void;
  fix: () => void;
  /** The field that is to be focused. */
  field: () => HTMLElement;
  /** The value that fixes `field`. */
  good: number;
  message: string | null;
}
const BAD: Bad[] = [
  { name: "the total", isArea: false, message: RANGE, good: 40,
    spoil: () => setNum(ui.total(), 401), fix: () => setNum(ui.total(), 40), field: () => ui.total() },
  { name: "an area field", isArea: true, message: null, good: 10,
    spoil: () => setNum(area("Diversity"), 401), fix: () => setNum(area("Diversity"), 10),
    field: () => ui.area("Diversity") },
  { name: "a total below the areas' sum", isArea: false, message: SUM, good: 10,
    spoil: () => {
      setNum(area("Diversity"), 10);
      setNum(ui.total(), 9);
    },
    fix: () => setNum(ui.total(), 10), field: () => ui.total() },
];

/** The field is invalid and the error is shown: before the first plan `Build plan` shows it. */
async function spoiled(bad: Bad, when: "before" | "after") {
  if (when === "after") {
    const ctx = await planned();
    bad.spoil();
    await tick(500);
    return ctx;
  }
  const ctx = await start({ plan: () => okPlan(BASIC) });
  fake();
  bad.spoil();
  await build();
  await tick(500);
  expect(ctx.api.posts()).toHaveLength(0);
  return ctx;
}
function errorShown(bad: Bad) {
  expect(invalidFields().length).toBeGreaterThan(0);
  if (bad.message) expect(screen.getByText(bad.message)).toBeVisible();
}
function errorGone() {
  expect(invalidFields()).toHaveLength(0);
  expect(screen.queryByText(RANGE)).toBeNull();
  expect(screen.queryByText(SUM)).toBeNull();
  expect(needsFix()).toHaveLength(0);
  expect(screen.queryByText(FIX_FIELD)).toBeNull();
}

describe.each(["before", "after"] as const)("%s the first plan", (when) => {
  it.each(BAD)(`R3 AC-11 ${when} the first plan, $name: the message goes as soon as it is valid`, async (bad) => {
    await spoiled(bad, when);
    errorShown(bad);
    bad.fix();
    await tick();
    errorGone();
    closeGroup();
    errorGone();
  });

  it.each(BAD)(`R3 AC-11 ${when} the first plan, $name: Needs a fix goes as soon as it is valid`, async (bad) => {
    await spoiled(bad, when);
    const field = bad.field();
    closeGroup();
    expect(needsFix().length).toBeGreaterThan(0);
    // typed into the kept field, so that the group stays closed
    expect(field.isConnected, "a closed group keeps its fields").toBe(true);
    setNum(field, bad.good);
    await tick();
    errorGone();
    expect(expandedFinished()).toBe("false");
  });

  it.each(BAD)(`R6 AC-11 ${when} the first plan, $name: the existing error doesn't reopen the group`, async (bad) => {
    await spoiled(bad, when);
    closeGroup();
    setSlider(17);
    await tick(500);
    fireEvent.click(ui.summer());
    await tick(500);
    setValue(ui.startY(), "2027");
    await tick(500);
    expect(expandedFinished()).toBe("false");
    expect(groupButton("When")).toHaveAttribute("aria-expanded", "true");
    expect(needsFix()).toHaveLength(1);
    expect(needsFix()[0]).toBeVisible();
  });

  it.each(["401", "-1"])(`R6 ${when} the first plan: a closed Advanced with area %s says Needs a fix by its button`, async (v) => {
    const bad = { ...BAD[1], spoil: () => setNum(area("Diversity"), v) };
    await spoiled(bad, when);
    const total = ui.total();
    const advanced = ui.advanced();
    fireEvent.click(advanced);
    await tick(500);
    expect(advanced).toHaveAttribute("aria-expanded", "false");
    expect(expandedFinished()).toBe("true");
    const byButton = () => {
      // the button and its wrappers that don't also hold the total field
      let el: HTMLElement | null = advanced;
      while (el && !el.contains(total)) {
        if (/Needs a fix/.test(norm(el))) return true;
        if (/^Needs a fix/.test(norm(el.nextElementSibling))) return true;
        el = el.parentElement;
      }
      return false;
    };
    expect(byButton(), `Needs a fix next to Advanced; group: ${norm(form())}`).toBe(true);
    // something else changes: Advanced stays closed
    setSlider(17);
    await tick(500);
    expect(advanced).toHaveAttribute("aria-expanded", "false");
    expect(byButton()).toBe(true);
    fireEvent.click(advanced);
    setNum(ui.area("Diversity"), 10);
    fireEvent.click(advanced);
    await tick();
    expect(byButton()).toBe(false);
  });
});

// Synthetic: every field that can be wrong is in one group, so a new error in a closed group can
// only be made by typing into its hidden field. R11: before the first plan nobody can do that.
it.each(BAD)("R6 after the first plan, $name: a new error does reopen the group", async (bad) => {
  await spoiled(bad, "after");
  const other = area("Social Sciences");
  closeGroup();
  expect(other.isConnected, "a closed group keeps its fields").toBe(true);
  setNum(other, 401);
  await tick(500);
  expect(expandedFinished()).toBe("true");
});

describe("R12 an existing error and a group the student closed", () => {
  // the fields a student can still reach with the group closed
  const FIELDS: [string, () => HTMLElement][] = [
    ["the summer checkbox", () => ui.summer()],
    ["the start year", () => ui.startY()],
    ["the slider", () => slider()],
  ];
  const AFTER: [string, () => Promise<{ api: { posts: () => unknown[] } }>][] = [
    ["a plan", () => planned()],
    ["doesn't fit", async () => {
      const ctx = await start({ plan: () => noFit() });
      fake();
      setSlider(20); // no search
      await build();
      expect(doesntFit()).not.toBeNull();
      return ctx;
    }],
  ];

  describe.each(AFTER)("after %s", (_n, setup) => {
    describe.each(FIELDS)("Enter in %s", (_f, field) => {
      it.each(BAD)("R12 $name: the group stays closed, nothing is sent", async (bad) => {
        const { api } = await setup();
        bad.spoil();
        await tick(500);
        closeGroup();
        const n = api.posts().length;
        await enterIn(field());
        await tick(1000);
        expect(expandedFinished()).toBe("false");
        expect(api.posts()).toHaveLength(n);
        expect(needsFix().length).toBeGreaterThan(0);
      });
    });
  });

  // so that the tests above don't pass only because Enter there does nothing
  it.each(FIELDS)("R12 control: Enter in %s does send a waiting change at once", async (_f, field) => {
    const { api } = await planned();
    setSlider(17);
    await enterIn(field());
    expect(api.posts()).toHaveLength(2);
  });

  it.each(BAD)("R11 R12 before the first plan, $name: Build plan does reopen the group", async (bad) => {
    const { api } = await spoiled(bad, "before");
    closeGroup();
    await press("Build plan");
    await tick(500);
    expect(expandedFinished()).toBe("true");
    expect(api.posts()).toHaveLength(0);
  });
});

describe("R4 Graduate one quarter later and Try again with an invalid field", () => {
  type Which = "Graduate one quarter later" | "Try again";
  type State = "before any plan" | "after a plan";
  async function view(which: Which, state: State) {
    if (which === "Graduate one quarter later") {
      const ctx = await start({
        plan: (b) => (state === "after a plan" && !b.include_summer ? okPlan(BASIC) : noFit()),
      });
      fake();
      setSlider(20); // no search
      await build();
      if (state === "after a plan") {
        fireEvent.click(ui.summer());
        await tick(401);
      }
      expect(doesntFit()).not.toBeNull();
      return ctx;
    }
    const h = held();
    const ctx = await start({ plan: h.plan });
    fake();
    await build();
    if (state === "before any plan") {
      await h.answer(0, noFit());
      fireEvent.click(ui.summer());
      await tick(400);
      await h.answer(2, serverError());
    } else {
      await h.answer(0, okPlan(BASIC));
      fireEvent.click(ui.summer());
      await tick(400);
      await h.answer(1, serverError());
    }
    return ctx;
  }

  describe.each(["Graduate one quarter later", "Try again"] as Which[])("R4 %s", (which) => {
    describe.each(["before any plan", "after a plan"] as State[])("%s", (state) => {
      it.each(BAD)(`R4 ${which} ${state}, $name: nothing changes or is sent; group open, field focused`, async (bad) => {
        const { api } = await view(which, state);
        const gradQ = (ui.gradQ() as HTMLSelectElement).value;
        const gradY = (ui.gradY() as HTMLSelectElement).value;
        openGroup(FINISHED);
        bad.spoil();
        await tick(500);
        if (bad.isArea) fireEvent.click(ui.advanced()); // closed by the student
        closeGroup();
        const n = api.posts().length;
        await focusAndClick(button(which));
        await tick(2000);
        expect(api.posts()).toHaveLength(n);
        expect(expandedFinished()).toBe("true");
        if (bad.isArea) {
          expect(screen.getByRole("button", { name: /^Advanced/ }))
            .toHaveAttribute("aria-expanded", "true");
        }
        expect(document.activeElement, `focus is on: ${norm(document.activeElement)}`).toBe(bad.field());
        expect(button(which)).toBeInTheDocument();
        expect(ui.gradQ()).toHaveValue(gradQ);
        expect(ui.gradY()).toHaveValue(gradY);
      });
    });
  });
});

describe("R5 an invalid or different form during the first search", () => {
  async function searching() {
    const ctx = await asked();
    await ctx.h.answer(0, noFit());
    expect(says(CHECKING)).toBe(true);
    return ctx;
  }
  const oldAnswerGone = () => {
    expect(says(CHECKING)).toBe(false);
    expect(doesntFit()).toBeNull();
    expect(noTable()).toBe(true);
    expect(useButton()).toBeNull();
    expect(autoLine()).toBeNull();
    // the chat's example button also names CSE 332, so look for the old answer's sentence
    expect(document.body.textContent).not.toContain("Courses that didn't fit");
  };
  /** The invalid value is typed in one step, so that no other valid form comes before it. */
  const INVALID: [string, () => HTMLElement, number, number, object][] = [
    ["the total", () => ui.total(), 401, 40, { TOTAL: 40 }],
    ["an area field", () => area("Diversity"), 401, 10, { DIV: 10 }],
  ];

  it.each(INVALID)("R5 %s made invalid: Fix the marked field… stands, nothing is sent", async (_n, field, bad) => {
    const { api, h } = await searching();
    setNum(field(), bad);
    await tick();
    expect(says(FIX_FIELD)).toBe(true);
    expect(says(BUILDING)).toBe(false);
    oldAnswerGone();
    await h.answer(1, okPlan(OTHER)); // the old search: ignored
    await tick(2000);
    expect(api.posts()).toHaveLength(2);
    expect(says(FIX_FIELD)).toBe(true);
    oldAnswerGone();
  });

  it.each(INVALID)("R5 %s invalid, then fixed to another form: Building your plan… until answered", async (_n, field, bad, good, credits) => {
    const { api, h } = await searching();
    const el = field();
    setNum(el, bad);
    await tick(1000);
    setNum(el, good);
    await tick(100);
    expect(says(FIX_FIELD)).toBe(false);
    expect(says(BUILDING)).toBe(true);
    oldAnswerGone();
    await tick(301);
    expect(says(BUILDING)).toBe(true);
    expect(api.posts()).toHaveLength(3);
    expect(api.bodies()[2]).toEqual({ ...defaultBody("cs"), completed_credits: credits });
    await h.answer(2, okPlan(BASIC));
    expect(says(BUILDING)).toBe(false);
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it("R5 a total below the areas' sum: Fix the marked field… stands", async () => {
    const { api } = await searching();
    setNum(area("Diversity"), 10);
    setNum(ui.total(), 9);
    await tick(2000);
    expect(api.posts()).toHaveLength(2);
    expect(says(FIX_FIELD)).toBe(true);
    expect(says(BUILDING)).toBe(false);
    expect(screen.getByText(SUM)).toBeVisible();
    oldAnswerGone();
    setNum(ui.total(), 10);
    await tick(100);
    expect(says(BUILDING)).toBe(true);
    expect(says(FIX_FIELD)).toBe(false);
  });

  it("R5 a change and then invalid: Fix the marked field… replaces Building your plan…", async () => {
    await searching();
    fireEvent.click(ui.summer());
    await tick(100);
    expect(says(BUILDING)).toBe(true);
    oldAnswerGone();
    setNum(ui.total(), 401);
    await tick(1000);
    expect(says(BUILDING)).toBe(false);
    expect(says(FIX_FIELD)).toBe(true);
    oldAnswerGone();
  });
});

// ---------- R7, R8, R9 ----------

const askSwitch = async () => {
  setValue(screen.getByRole("combobox", { name: "Major" }), "hcde");
  await tick();
  return screen.getByRole("dialog");
};

describe("R7 a waiting update while the switch question is open", () => {
  async function open() {
    const ctx = await planned();
    setSlider(16);
    await tick(200);
    const dialog = await askSwitch();
    await tick(5000);
    expect(ctx.api.posts()).toHaveLength(1);
    return { ...ctx, dialog };
  }

  it("R7 AC-16 Cancel starts the 400 ms again", async () => {
    const { api, dialog } = await open();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await tick();
    await tick(398);
    expect(api.posts()).toHaveLength(1);
    await tick(3);
    expect(api.bodies()).toEqual([defaultBody("cs"), { ...defaultBody("cs"), max_credits: 16 }]);
    await tick(2000);
    expect(api.posts()).toHaveLength(2);
  });

  it("R7 AC-16 Switch: it is never sent", async () => {
    const { api, dialog } = await open();
    fireEvent.click(within(dialog).getByRole("button", { name: "Switch" }));
    await tick();
    await tick(5000);
    expect(api.posts()).toHaveLength(1);
    expect(noTable()).toBe(true);
    await build();
    expect(api.bodies()[1]).toEqual(defaultBody("hcde"));
  });
});

describe("R8 the slider's spoken value", () => {
  it("R8 singular at 1, plural at 2, singular again", async () => {
    await start();
    for (const [n, text] of [[1, "Up to 1 credit"], [2, "Up to 2 credits"], [1, "Up to 1 credit"]] as const) {
      setSlider(n);
      expect(slider().getAttribute("aria-valuetext")).toBe(text);
    }
  });
});

describe("R9 Escape closes only the topmost thing", () => {
  const details = () =>
    okJson({
      id: "CSE 121", title: titleOf("CSE 121"), credits: 4, prereqs: [], recommended: [],
      offered: ["AU"], gen_ed: ["RSN"], unlocks: [],
    });
  const panel = () => screen.queryByRole("region", { name: /^CSE 121(?!\d)/ });
  async function withDetails() {
    const ctx = await planned({ details });
    fireEvent.click(classButton("CSE 121"));
    await tick();
    expect(panel()).not.toBeNull();
    return ctx;
  }
  /** Escape on the focused element; a native dialog gets the browser's `cancel` too. */
  async function escape() {
    const el = (document.activeElement ?? document.body) as HTMLElement;
    const dialog = el.closest("dialog") ?? document.querySelector("dialog[open]");
    const notPrevented = fireEvent.keyDown(el, { key: "Escape", code: "Escape" });
    if (notPrevented && dialog) fireEvent(dialog, new Event("cancel", { cancelable: true }));
    await tick();
  }

  it("R9 AC-10 the course search's list closes first, then the details", async () => {
    await withDetails();
    openGroup(FINISHED);
    const combo = ui.combo();
    combo.focus();
    setValue(combo, "CSE");
    expect(screen.queryByRole("listbox")).not.toBeNull();
    await escape();
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(panel()).not.toBeNull();
    expect(classButton("CSE 121")).toHaveAttribute("aria-pressed", "true");
    await escape();
    expect(panel()).toBeNull();
  });

  it("R9 AC-10 the switch question closes first, then the details", async () => {
    await withDetails();
    screen.getByRole("combobox", { name: "Major" }).focus();
    const dialog = await askSwitch();
    if (!dialog.contains(document.activeElement)) {
      within(dialog).getByRole("button", { name: "Cancel" }).focus();
    }
    await escape();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("combobox", { name: "Major" })).toHaveValue("cs");
    expect(panel()).not.toBeNull();
    expect(screen.getByRole("table")).toBeInTheDocument();
    classButton("CSE 121").focus();
    await escape();
    expect(panel()).toBeNull();
  });
});

describe("harness: posted(api, n)", () => {
  const fakeApi = (late: number) => {
    const list: number[] = [1, 2];
    if (late) setTimeout(() => list.push(3), late);
    return { posts: () => list };
  };
  it("passes with exactly n", async () => {
    await posted(fakeApi(0), 2);
  });
  it("fails on a request that comes 450 ms late", async () => {
    await expect(posted(fakeApi(450), 2)).rejects.toThrow(/no request after/);
  });
});
