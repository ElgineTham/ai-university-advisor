import { describe, expect, it } from "vitest";
import { AREA_CODES, AREA_LABELS } from "./fixtures";
import { built, openGroup, screen, setNum, setupApp, ui } from "./helpers";

function expectLinked(field: HTMLElement, msg: string) {
  expect(field).toHaveAttribute("aria-invalid", "true");
  expect(field).toHaveAccessibleDescription(expect.stringContaining(msg));
}
function expectNotLinked(field: HTMLElement, msg: string) {
  expect(field).not.toHaveAttribute("aria-invalid", "true");
  expect(field).not.toHaveAccessibleDescription(expect.stringContaining(msg));
}

async function submit(user: any) {
  await built(user);
}

describe("AC-08 credits from elsewhere", () => {
  it("AC-08 total 45 only gives {TOTAL:45}", async () => {
    const { api, user } = await setupApp();
    setNum(ui.total(), 45);
    await submit(user);
    expect(api.bodies()[0].completed_credits).toEqual({ TOTAL: 45 });
  });

  it("AC-08 total plus areas, still sent after Advanced is collapsed", async () => {
    const { api, user } = await setupApp();
    setNum(ui.total(), 45);
    await user.click(ui.advanced());
    expect(ui.advanced()).toHaveAttribute("aria-expanded", "true");
    setNum(ui.area("Arts and Humanities"), 10);
    setNum(ui.area("English Composition"), 5);
    await user.click(ui.advanced());
    expect(ui.advanced()).toHaveAttribute("aria-expanded", "false");
    await submit(user);
    expect(api.bodies()[0].completed_credits).toEqual({ TOTAL: 45, "A&H": 10, C: 5 });
  });

  it("AC-08 area only with empty total gives {SSc:5}", async () => {
    const { api, user } = await setupApp();
    await user.click(ui.advanced());
    setNum(ui.area("Social Sciences"), 5);
    await submit(user);
    expect(api.bodies()[0].completed_credits).toEqual({ SSc: 5 });
  });

  it("AC-08 completed_credits key is omitted when everything is empty", async () => {
    const { api, user } = await setupApp();
    await submit(user);
    expect(Object.keys(api.bodies()[0]).sort()).toEqual(
      ["completed", "graduate_by", "include_summer", "major", "max_credits", "start", "starting_points"].sort(),
    );
    expect("completed_credits" in api.bodies()[0]).toBe(false);
  });

  it("AC-08 help text explains the total and Advanced", async () => {
    await setupApp();
    openGroup("What you've finished"); // redesign, section 5
    const text = document.body.textContent ?? "";
    expect(text).toMatch(/AP/);
    expect(text).toMatch(/transfer/i);
    expect(text).toMatch(/Advanced/);
    expect(text).toMatch(/other college credit/i);
    expect(text).toMatch(/gen-ed/i);
  });
});

describe("AC-09 Advanced inputs", () => {
  it("AC-09 exactly eight labelled inputs, in order", async () => {
    const { user } = await setupApp();
    await user.click(ui.advanced());
    const spins = screen.getAllByRole("spinbutton");
    // total, then the 8 areas (max credits is a slider: redesign, section 5)
    expect(spins).toHaveLength(9);
    AREA_LABELS.forEach((label, i) => expect(spins[1 + i]).toHaveAccessibleName(label));
  });

  it("AC-09 entering 1..8 maps to C, RSN, W, A&H, SSc, NSc, AoI, DIV", async () => {
    const { api, user } = await setupApp();
    await user.click(ui.advanced());
    AREA_LABELS.forEach((label, i) => setNum(ui.area(label), i + 1));
    await submit(user);
    const expected: Record<string, number> = {};
    AREA_CODES.forEach((c, i) => (expected[c] = i + 1));
    expect(api.bodies()[0].completed_credits).toEqual(expected);
  });
});

describe("AC-10 summer", () => {
  it("AC-10 checking Include summer quarters sends include_summer true", async () => {
    const { api, user } = await setupApp();
    await user.click(ui.summer());
    await submit(user);
    expect(api.bodies()[0].include_summer).toBe(true);
  });

  it("AC-10 Summer start quarter implies include_summer", async () => {
    const { api, user } = await setupApp();
    await user.selectOptions(ui.startQ(), "SU");
    await user.selectOptions(ui.startY(), "2027");
    expect(ui.summer()).not.toBeChecked();
    await submit(user);
    expect(api.bodies()[0].start).toBe("SU2027");
    expect(api.bodies()[0].include_summer).toBe(true);
  });

  it("AC-10 Summer graduate-by quarter implies include_summer", async () => {
    const { api, user } = await setupApp();
    await user.selectOptions(ui.gradQ(), "SU");
    await submit(user);
    expect(api.bodies()[0].graduate_by).toBe("SU2030");
    expect(api.bodies()[0].include_summer).toBe(true);
  });

  it("AC-10 non-summer quarters with the box unchecked stay false", async () => {
    const { api, user } = await setupApp();
    await user.selectOptions(ui.startQ(), "WI");
    await user.selectOptions(ui.gradQ(), "AU");
    await submit(user);
    expect(api.bodies()[0].include_summer).toBe(false);
    expect(api.bodies()[0].start).toBe("WI2026");
    expect(api.bodies()[0].graduate_by).toBe("AU2030");
  });
});

// Redesign, section 5: max credits is a slider from 1 to 20, so a wrong number can't be entered.
describe("AC-21 max credits limits", () => {
  const MSG = "Enter a whole number from 1 to 20.";
  it.each([
    ["0", 1],
    ["21", 20],
  ])("AC-21 %s can't be set: the slider stops at %i", async (typed, sent) => {
    const { api, user } = await setupApp();
    setNum(ui.maxCredits(), typed);
    expect(ui.maxCredits()).toHaveValue(String(sent));
    await submit(user);
    expect(api.bodies()[0].max_credits).toBe(sent);
  });

  it.each([1, 20])("AC-21 max credits %i is accepted", async (v) => {
    const { api, user } = await setupApp();
    setNum(ui.maxCredits(), v);
    await submit(user);
    expect(screen.queryByText(MSG)).toBeNull();
    expect(api.bodies()).toHaveLength(1);
    expect(api.bodies()[0].max_credits).toBe(v);
  });
});

describe("AC-22 credits elsewhere validation", () => {
  const MSG = "Enter a whole number from 0 to 400.";
  it.each(["-1", "401", "2.5"])("AC-22 total %s is rejected", async (v) => {
    const { api, user } = await setupApp();
    setNum(ui.total(), v);
    await user.click(ui.build());
    expect(await screen.findByText(MSG)).toBeInTheDocument();
    expectLinked(ui.total(), MSG);
    expect(api.posts()).toHaveLength(0);
  });

  it("AC-22 an Advanced field of 401 is rejected", async () => {
    const { api, user } = await setupApp();
    await user.click(ui.advanced());
    setNum(ui.area("Diversity"), 401);
    await user.click(ui.build());
    expect(await screen.findByText(MSG)).toBeInTheDocument();
    expectLinked(ui.area("Diversity"), MSG);
    expect(api.posts()).toHaveLength(0);
  });

  it("AC-22 an Advanced field of -1 is rejected", async () => {
    const { api, user } = await setupApp();
    await user.click(ui.advanced());
    setNum(ui.area("Diversity"), -1);
    await user.click(ui.build());
    expect(await screen.findByText(MSG)).toBeInTheDocument();
    expectLinked(ui.area("Diversity"), MSG);
    expect(api.posts()).toHaveLength(0);
  });

  it("AC-22 total 0 is accepted and sent as TOTAL:0", async () => {
    const { api, user } = await setupApp();
    setNum(ui.total(), 0);
    await submit(user);
    expect(api.bodies()[0].completed_credits).toEqual({ TOTAL: 0 });
  });

  it("AC-22 total 400 is accepted", async () => {
    const { api, user } = await setupApp();
    setNum(ui.total(), 400);
    await submit(user);
    expect(api.bodies()[0].completed_credits).toEqual({ TOTAL: 400 });
  });

  it("AC-22 an area of 0 is sent as 0 and 400 is accepted", async () => {
    const { api, user } = await setupApp();
    await user.click(ui.advanced());
    setNum(ui.area("Diversity"), 0);
    setNum(ui.area("Reasoning"), 400);
    await submit(user);
    expect(api.bodies()[0].completed_credits).toEqual({ DIV: 0, RSN: 400 });
  });
});

describe("AC-23 total versus area sum", () => {
  const MSG = "Credits earned elsewhere must be at least the sum of the per-area credits.";
  it("AC-23 total 10 with A&H 15 is rejected", async () => {
    const { api, user } = await setupApp();
    setNum(ui.total(), 10);
    await user.click(ui.advanced());
    setNum(ui.area("Arts and Humanities"), 15);
    await user.click(ui.build());
    expect(await screen.findByText(MSG)).toBeInTheDocument();
    expectLinked(ui.total(), MSG);
    expectNotLinked(ui.maxCredits(), MSG);
    expect(api.posts()).toHaveLength(0);
  });

  it("AC-23 total 14 with areas summing to 15 is rejected", async () => {
    const { api, user } = await setupApp();
    setNum(ui.total(), 14);
    await user.click(ui.advanced());
    setNum(ui.area("Arts and Humanities"), 10);
    setNum(ui.area("English Composition"), 5);
    await user.click(ui.build());
    expect(await screen.findByText(MSG)).toBeInTheDocument();
    expectLinked(ui.total(), MSG);
    expectNotLinked(ui.maxCredits(), MSG);
    expect(api.posts()).toHaveLength(0);
  });

  it("AC-23 total 15 with A&H 15 is accepted", async () => {
    const { api, user } = await setupApp();
    setNum(ui.total(), 15);
    await user.click(ui.advanced());
    setNum(ui.area("Arts and Humanities"), 15);
    await submit(user);
    expect(screen.queryByText(MSG)).toBeNull();
    expect(api.bodies()[0].completed_credits).toEqual({ TOTAL: 15, "A&H": 15 });
  });
});
