import { describe, expect, it, vi } from "vitest";
import { API_BASE } from "../src/api";
import { BASE, PLAN_A } from "./fixtures";
import { screen, setupApp, ui, within } from "./helpers";

const optionTexts = (sel: HTMLElement) =>
  within(sel).getAllByRole("option").map((o) => o.textContent);
const optionValues = (sel: HTMLElement) =>
  within(sel).getAllByRole("option").map((o) => (o as HTMLOptionElement).value);
const range = (a: number, b: number) =>
  Array.from({ length: b - a + 1 }, (_, i) => String(a + i));

describe("AC-01 header and tabs", () => {
  it("AC-01 shows h1, current Plan tab and an enabled Chat tab", async () => {
    await setupApp();
    expect(
      screen.getByRole("heading", { level: 1, name: "UW Advisor" }),
    ).toBeInTheDocument();
    const plan = screen.getByRole("button", { name: "Plan" });
    expect(plan).toBeEnabled();
    expect(plan).toHaveAttribute("aria-current", "page");
    const chat = screen.getByRole("button", { name: "Chat" });
    expect(chat).toBeEnabled();
    expect(chat).not.toHaveAttribute("aria-current", "page");
    expect(screen.queryByRole("button", { name: "Chat (coming soon)" })).toBeNull();
  });

  it("AC-01 form has accessible name Plan settings", async () => {
    await setupApp();
    expect(screen.getByRole("form", { name: "Plan settings" })).toBeInTheDocument();
  });
});

describe("AC-02 mount request", () => {
  it("AC-02 calls GET /courses and GET /majors exactly once each on mount", async () => {
    const { api } = await setupApp();
    expect(API_BASE).toBe("http://127.0.0.1:8000");
    expect(api.fn).toHaveBeenCalledTimes(2);
    expect(api.urls().sort()).toEqual([`${BASE}/courses`, `${BASE}/majors`]);
    for (const [, init] of api.fn.mock.calls as any[][]) {
      expect(String(init?.method ?? "GET").toUpperCase()).toBe("GET");
    }
  });
});

describe("AC-03 defaults", () => {
  it("AC-03 quarter and year defaults", async () => {
    await setupApp();
    expect(ui.startQ()).toHaveValue("AU");
    expect(ui.startY()).toHaveValue("2026");
    expect(ui.gradQ()).toHaveValue("SP");
    expect(ui.gradY()).toHaveValue("2030");
  });

  it("AC-03 quarter options are Autumn, Winter, Spring, Summer (AU, WI, SP, SU)", async () => {
    await setupApp();
    for (const sel of [ui.startQ(), ui.gradQ()]) {
      expect(optionTexts(sel)).toEqual(["Autumn", "Winter", "Spring", "Summer"]);
      expect(optionValues(sel)).toEqual(["AU", "WI", "SP", "SU"]);
    }
  });

  it("AC-03 year options are exactly 2024 to 2034", async () => {
    await setupApp();
    expect(optionTexts(ui.startY())).toEqual(range(2024, 2034));
    expect(optionTexts(ui.gradY())).toEqual(range(2024, 2034));
  });

  it("AC-03 summer unchecked, max credits 15, credits elsewhere empty, Advanced collapsed", async () => {
    await setupApp();
    expect(ui.summer()).not.toBeChecked();
    expect(ui.maxCredits()).toHaveValue("15"); // section 5: a slider
    expect(ui.total()).toHaveValue(null);
    expect(ui.advanced()).toHaveAttribute("aria-expanded", "false");
    const area = screen.queryByLabelText("English Composition");
    if (area) expect(area).not.toBeVisible();
    expect(screen.queryByRole("spinbutton", { name: "English Composition" })).toBeNull();
  });

  it("AC-03 course-list error text is absent when /courses succeeds", async () => {
    await setupApp();
    expect(screen.queryByText("Couldn't load the course list. Is the API running?")).toBeNull();
    expect(ui.combo()).toBeEnabled();
  });
});

describe("AC-04 current-year dependence", () => {
  it("AC-04 with system time 2030-03-01 years are 2028-2038, defaults Autumn 2030 / Spring 2034", async () => {
    vi.setSystemTime(new Date("2030-03-01T12:00:00"));
    await setupApp();
    expect(optionTexts(ui.startY())).toEqual(range(2028, 2038));
    expect(optionTexts(ui.gradY())).toEqual(range(2028, 2038));
    expect(ui.startQ()).toHaveValue("AU");
    expect(ui.startY()).toHaveValue("2030");
    expect(ui.gradQ()).toHaveValue("SP");
    expect(ui.gradY()).toHaveValue("2034");
  });
});

describe("AC-05 default request", () => {
  it("AC-05 sends one POST /plan with the exact default body and JSON header", async () => {
    const { api, user } = await setupApp();
    await user.click(ui.build());
    await screen.findByRole("heading", { level: 2, name: "Your plan" });
    const posts = api.posts();
    expect(posts).toHaveLength(1);
    const [url, init] = posts[0];
    expect(String(url)).toBe(`${BASE}/plan`);
    expect(new Headers(init.headers).get("content-type")).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({
      start: "AU2026",
      graduate_by: "SP2030",
      completed: [],
      max_credits: 15,
      include_summer: false,
      starting_points: { programming: "CSE 121" },
      major: "cs",
    });
    expect(PLAN_A.total_credits).toBe(33);
  });
});
