import { describe, expect, it } from "vitest";
import { BASE } from "./fixtures";
import {
  norm, openGroup, optionNames, pick, posted, screen, setupApp, typeQuery, ui, within,
} from "./helpers";

const selectedList = () => {
  openGroup("What you've finished"); // redesign, section 5
  return screen.getByRole("list", { name: "Selected courses" });
};
const selectedIds = () =>
  within(selectedList())
    .getAllByRole("listitem")
    .map((li) => norm(li));

describe("AC-06 picker", () => {
  it("AC-06 'cse 12' shows exactly CSE 121, 122, 123 in order with id then title names", async () => {
    const { user } = await setupApp();
    await user.type(ui.combo(), "cse 12");
    const lb = screen.getByRole("listbox");
    const opts = within(lb).getAllByRole("option");
    expect(opts).toHaveLength(3);
    expect(opts[0]).toHaveAccessibleName(/^CSE 121 Introduction to Computer Programming I/);
    expect(opts[1]).toHaveAccessibleName(/^CSE 122 Introduction to Computer Programming II/);
    expect(opts[2]).toHaveAccessibleName(/^CSE 123 Introduction to Computer Programming III/);
  });

  it("AC-06 'calculus' matches only MATH 124 (title match)", async () => {
    const { user } = await setupApp();
    await user.type(ui.combo(), "calculus");
    const names = optionNames();
    expect(names).toHaveLength(1);
    expect(names[0]).toMatch(/^MATH 124 Calculus with Analytic Geometry I/);
  });

  it("AC-06 clicking an option selects it, clears the query and stops offering it", async () => {
    const { user } = await setupApp();
    await user.type(ui.combo(), "cse 12");
    const opt = within(screen.getByRole("listbox")).getAllByRole("option")[1];
    await user.click(opt);
    expect(ui.combo()).toHaveValue("");
    expect(selectedIds()).toHaveLength(1);
    expect(selectedIds()[0]).toContain("CSE 122");
    expect(
      within(selectedList()).getByRole("button", { name: "Remove CSE 122" }),
    ).toBeInTheDocument();
    await user.type(ui.combo(), "cse 12");
    const names = optionNames();
    expect(names).toHaveLength(2);
    expect(names[0]).toMatch(/^CSE 121 /);
    expect(names[1]).toMatch(/^CSE 123 /);
  });
});

describe("AC-07 keyboard selection and order", () => {
  it("AC-07 ArrowDown then Enter selects CSE 121", async () => {
    const { user } = await setupApp();
    await user.type(ui.combo(), "cse");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(selectedIds()).toHaveLength(1);
    expect(selectedIds()[0]).toContain("CSE 121");
    expect(ui.combo()).toHaveValue("");
  });

  it("AC-07 ArrowDown twice then Enter selects the second match", async () => {
    const { user } = await setupApp();
    await user.type(ui.combo(), "cse");
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(selectedIds()).toHaveLength(1);
    expect(selectedIds()[0]).toContain("CSE 122");
  });

  it("AC-07 ArrowDown, ArrowDown, ArrowUp then Enter selects the first match", async () => {
    const { user } = await setupApp();
    await user.type(ui.combo(), "cse");
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowUp}{Enter}");
    expect(selectedIds()).toHaveLength(1);
    expect(selectedIds()[0]).toContain("CSE 121");
  });

  it("AC-07 selections keep picked order in the POST and Remove works", async () => {
    const { api, user } = await setupApp();
    await pick(user, "cse 123", "CSE 123");
    await pick(user, "cse 121", "CSE 121");
    const buttons = within(selectedList()).getAllByRole("button");
    expect(buttons).toHaveLength(2);
    expect(buttons[0]).toHaveAccessibleName("Remove CSE 123");
    expect(buttons[1]).toHaveAccessibleName("Remove CSE 121");

    await user.click(ui.build());
    await screen.findByRole("heading", { level: 2, name: "Your plan" });
    expect(api.bodies()[0].completed).toEqual(["CSE 123", "CSE 121"]);

    openGroup("What you've finished");
    await user.click(screen.getByRole("button", { name: "Remove CSE 123" }));
    expect(screen.queryByRole("button", { name: "Remove CSE 123" })).toBeNull();
    // redesign, section 6: the change is sent by itself
    await posted(api, 2);
    expect(api.bodies()).toHaveLength(2);
    expect(api.bodies()[1].completed).toEqual(["CSE 121"]);
  });
});

describe("AC-26 course list failure", () => {
  it.each([["reject" as const], ["http500" as const]])(
    "AC-26 /courses %s disables the picker, shows the message, planning still works",
    async (mode) => {
      const { api, user } = await setupApp({ courses: mode });
      expect(ui.combo()).toBeDisabled();
      expect(
        screen.getByText("Couldn't load the course list. Is the API running?"),
      ).toBeInTheDocument();
      await user.click(ui.build());
      await screen.findByRole("heading", { level: 2, name: "Your plan" });
      expect(api.posts()).toHaveLength(1);
      expect(api.bodies()[0].completed).toEqual([]);
      expect(String(api.posts()[0][0])).toBe(`${BASE}/plan`);
    },
  );
});

describe("AC-29 picker edge cases", () => {
  it("AC-29 whitespace and case are normalised in the query", async () => {
    const { user } = await setupApp();
    await user.type(ui.combo(), "   CSE    121  ");
    expect(optionNames()).toHaveLength(1);
    expect(optionNames()[0]).toMatch(/^CSE 121 /);
    await typeQuery(user, "Cse 121");
    expect(optionNames()).toHaveLength(1);
    expect(optionNames()[0]).toMatch(/^CSE 121 /);
  });

  it("AC-29 empty and whitespace-only queries show no options", async () => {
    const { user } = await setupApp();
    expect(optionNames()).toEqual([]);
    await user.type(ui.combo(), "   ");
    expect(optionNames()).toEqual([]);
  });

  it("AC-29 a query that matches nothing shows no options and sends no request", async () => {
    const { api, user } = await setupApp();
    await user.type(ui.combo(), "zzzz");
    expect(optionNames()).toEqual([]);
    // only the two mount requests: /courses and /majors
    expect(api.fn).toHaveBeenCalledTimes(2);
  });

  it.each([8, 9, 10])(
    "AC-29 a list of %i matching courses shows at most 8 options, in order",
    async (n) => {
      const courses = Array.from({ length: n }, (_, i) => ({
        id: `CSE ${101 + i}`,
        title: `Course ${i}`,
        credits: 4,
      }));
      const { user } = await setupApp({ courses });
      await user.type(ui.combo(), "cse 1");
      const names = optionNames();
      expect(names).toHaveLength(Math.min(8, n));
      names.forEach((nm, i) => expect(nm).toMatch(new RegExp(`^CSE ${101 + i} `)));
    },
  );
});
