import { describe, expect, it } from "vitest";
import { BASE, DETAILS_311 } from "./fixtures";
import {
  built,
  classButton,
  deferred,
  jsonResponse,
  norm,
  okJson,
  openDetails,
  screen,
  setupApp,
  ui,
  waitFor,
  within,
} from "./helpers";

const NAME_311 = "CSE 311 Foundations of Computing I";

describe("AC-16 course details", () => {
  it("AC-16 requests the encoded URL, shows Loading… then the details", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupApp({ details: () => d.promise });
    await built(user);
    await user.click(classButton("CSE 311"));
    expect(api.urls()).toContain(`${BASE}/courses/CSE%20311`);
    // redesign, section 10: a region beside the plan, not a modal dialog
    const region = await screen.findByRole("region", { name: /^CSE 311/ });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(norm(region)).toContain("Loading…");

    d.resolve(okJson(DETAILS_311));
    const loaded = await screen.findByRole("region", { name: NAME_311 });
    const t = norm(loaded);
    expect(t).not.toContain("Loading…");
    expect(t).toContain("4 credits");
    expect(t).toContain("Offered: Autumn, Winter, Spring");
    expect(t).toContain("Prerequisites: (CSE 123 or CSE 143) and MATH 124");
    expect(t).toContain("Unlocks: CSE 312, CSE 332");
    expect(t).toContain("Counts toward: Reasoning");
  });

  it("AC-16 opening details issues exactly one GET for that course", async () => {
    const { api, user } = await setupApp();
    await openDetails(user);
    await screen.findByRole("region", { name: NAME_311 });
    expect(api.urls().filter((u) => u === `${BASE}/courses/CSE%20311`)).toHaveLength(1);
  });
});

describe("AC-17 prerequisite and unlock text", () => {
  async function dialogFor(details: object) {
    const { user } = await setupApp({ details: () => okJson({ ...DETAILS_311, ...details }) });
    await openDetails(user);
    const dialog = await screen.findByRole("region", { name: NAME_311 });
    return norm(dialog);
  }

  it("AC-17 no prerequisites -> None", async () => {
    expect(await dialogFor({ prereqs: [] })).toContain("Prerequisites: None");
  });

  it("AC-17 a single group of alternatives has no parentheses", async () => {
    const t = await dialogFor({ prereqs: [["CSE 123", "CSE 143"]] });
    expect(t).toContain("Prerequisites: CSE 123 or CSE 143");
    expect(t).not.toContain("(CSE 123");
  });

  it("AC-17 a single single-id group", async () => {
    expect(await dialogFor({ prereqs: [["CSE 143"]] })).toContain("Prerequisites: CSE 143");
  });

  it("AC-17 several groups: singletons bare, multi-id groups parenthesised", async () => {
    const t = await dialogFor({ prereqs: [["CSE 143"], ["MATH 125", "MATH 135"]] });
    expect(t).toContain("Prerequisites: CSE 143 and (MATH 125 or MATH 135)");
  });

  it("AC-17 no unlocks", async () => {
    expect(await dialogFor({ unlocks: [] })).toContain("Unlocks: nothing in this course list");
  });

  it("AC-17 empty gen_ed shows no Counts toward text", async () => {
    expect(await dialogFor({ gen_ed: [] })).not.toContain("Counts toward");
  });

  it("AC-17 gen_ed names use display names, an unknown code is unchanged", async () => {
    const t = await dialogFor({ gen_ed: ["A&H", "DIV", "XYZ"] });
    expect(t).toContain("Counts toward: Arts and Humanities, Diversity, XYZ");
  });

  it("AC-17 offered including Summer", async () => {
    const t = await dialogFor({ offered: ["AU", "SU"] });
    expect(t).toContain("Offered: Autumn, Summer");
  });
});

describe("AC-18 closing the dialog", () => {
  it("AC-18 Close button closes and focus returns to the CSE 311 button", async () => {
    const { user } = await setupApp();
    await openDetails(user);
    const dialog = await screen.findByRole("region", { name: NAME_311 });
    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("region", { name: NAME_311 })).toBeNull();
    expect(classButton("CSE 311")).toHaveFocus();
  });

  it("AC-18 Escape closes and focus returns to the CSE 311 button", async () => {
    const { user } = await setupApp();
    await openDetails(user);
    await screen.findByRole("region", { name: NAME_311 });
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("region", { name: NAME_311 })).toBeNull());
    expect(classButton("CSE 311")).toHaveFocus();
  });
});

describe("AC-27 details failure", () => {
  it.each([
    ["HTTP 500", () => jsonResponse(500, { error: "x", message: "y" })],
    ["network error", () => Promise.reject(new TypeError("Failed to fetch"))],
    ["HTTP 404", () => jsonResponse(404, { error: "unknown_course", message: "nope" })],
  ])("AC-27 %s shows the error and the dialog can still be closed", async (_n, details) => {
    const { user } = await setupApp({ details: details as any });
    await openDetails(user);
    const dialog = screen.getByRole("region", { name: /^CSE 311/ });
    await waitFor(() => expect(norm(dialog)).toContain("Couldn't load course details."));
    expect(screen.queryByRole("dialog")).toBeNull();
    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("region", { name: /^CSE 311/ })).toBeNull();
  });
});
