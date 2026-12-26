/**
 * specs/major-choice.md, section 5 (website): AC-9, AC-10, AC-11, AC-20 to AC-23, AC-25, AC-26,
 * AC-28 and the start with a single major. AC ids in test names are from that spec.
 */
import { act, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../src/App";
import {
  BASE, CS_AREAS, CS_MAJOR, DETAILS_311, HCDE_AREAS, HCDE_MAJOR, INFEASIBLE, PLAN_A, feasible,
} from "./fixtures";
import {
  chatReply, deferred, fireEvent, jsonResponse, liveStream, mockApi, norm, okJson, okStream,
  openDetails, openGroup, pick, posted, readBlob, screen, selectIn, setNum, settle, ui, waitFor,
  within, type ApiOpts, type User,
} from "./helpers";

const QUESTION = "What's your major?";
const NETWORK_MSG = "Can't reach the advisor. Is the API running?";
const ADVISER = "Best for a human adviser";
const ADMISSION_Q = HCDE_MAJOR.admission.question;
const OPENS_NOTE =
  "This plan assumes you're admitted for Autumn 2027. That's the earliest possible, and it isn't guaranteed.";
const SUGGESTED_NOTE =
  "These courses are suggestions, and others count too: MATH 124, STAT 220.";
const DRAFT_NOTE =
  "HCDE plans are a draft. No HCDE adviser has checked them yet, so confirm yours with one.";

const MAJORS = { cs: CS_MAJOR, hcde: HCDE_MAJOR } as const;
type Id = keyof typeof MAJORS;
const DIRECTIONS: [Id, Id][] = [["cs", "hcde"], ["hcde", "cs"]];
const confirmText = (to: Id) => `Switch to ${MAJORS[to].short}? This clears your chat and plan.`;

// ---------- page ----------

async function open(search: string, opts: ApiOpts = {}) {
  window.history.replaceState(null, "", "/" + search);
  const api = mockApi(opts);
  const user = userEvent.setup();
  const view = render(<App />);
  await settle();
  await settle();
  return { api, user, view };
}

/** Open with a major in the address and wait for the major dropdown. */
async function openAt(id: Id, opts: ApiOpts = {}) {
  const ctx = await open(`?major=${id}`, opts);
  await screen.findByRole("combobox", { name: "Major" });
  await settle();
  return ctx;
}

async function flush(write: () => void = () => {}) {
  await act(async () => {
    write();
    for (let i = 0; i < 4; i++) await new Promise((r) => setTimeout(r, 0));
  });
}

const params = () => new URLSearchParams(window.location.search);
const majorSelect = () =>
  screen.getByRole("combobox", { name: "Major" }) as HTMLSelectElement;
const dialog = () => screen.queryByRole("dialog") ?? screen.queryByRole("alertdialog");
const nav = () => screen.getByRole("navigation");
const tab = (name: "Chat" | "Plan") => within(nav()).getByRole("button", { name });
const goTo = (user: User, name: "Chat" | "Plan") => user.click(tab(name));

async function choose(user: User, to: Id) {
  await user.selectOptions(majorSelect(), to);
  await flush();
}
async function answerDialog(user: User, name: "Switch" | "Cancel") {
  await user.click(within(dialog() as HTMLElement).getByRole("button", { name }));
  await flush();
}
/** Choose the other major and confirm; fails if no dialog was asked. */
async function confirmSwitch(user: User, to: Id) {
  await choose(user, to);
  expect(dialog()).not.toBeNull();
  await answerDialog(user, "Switch");
  expect(dialog()).toBeNull();
}
function expectOn(id: Id) {
  expect(majorSelect()).toHaveValue(id);
  expect(params().get("major")).toBe(id);
}

// ---------- chat ----------

const chat = () => screen.getByRole("region", { name: "Chat" });
const box = () =>
  within(chat()).getByRole("textbox", { name: "Message" }) as HTMLTextAreaElement;
const sendBtn = () => within(chat()).getByRole("button", { name: "Send" });
const logText = () => {
  const el = within(chat()).queryByRole("log", { name: "Conversation" });
  return el ? norm(el) : "";
};
const newChat = () => within(chat()).queryByRole("button", { name: "New chat" });
const retry = () => within(chat()).queryByRole("button", { name: "Try again" });
const example = (name: string) => within(chat()).queryByRole("button", { name });

async function send(user: User, text: string) {
  fireEvent.change(box(), { target: { value: text } });
  await user.click(sendBtn());
  await flush();
}

function expectEmptyChat(id: Id) {
  const major = MAJORS[id];
  expect(logText()).toBe("");
  expect(newChat()).toBeNull();
  expect(retry()).toBeNull();
  expect(box()).toHaveValue("");
  expect(
    within(chat()).getByRole("heading", { name: `Ask about your ${major.short} degree` }),
  ).toBeInTheDocument();
  for (const e of major.examples) expect(example(e)).toBeEnabled();
  const other = id === "cs" ? HCDE_MAJOR : CS_MAJOR;
  for (const e of other.examples) expect(example(e)).toBeNull();
}

// ---------- plan ----------

// redesign, section 5: the selects are in groups
const admission = () => selectIn(ADMISSION_Q);
const START_Q = "Where are you starting in programming?";
const planHeading = () => screen.queryByRole("heading", { level: 2, name: "Your plan" });

async function build(user: User) {
  await user.click(ui.build());
  await flush();
}

async function openAdvanced(user: User) {
  if (ui.advanced().getAttribute("aria-expanded") !== "true") await user.click(ui.advanced());
}

/** The Plan tab is open: the form is at its defaults for `id` and there are no results. */
async function expectFreshPlan(user: User, id: Id) {
  expect(planHeading()).toBeNull();
  expect(screen.queryByRole("table")).toBeNull();
  expect(within(ui.results()).queryByRole("alert")).toBeNull();
  expect(norm(ui.results())).not.toContain("credits planned");
  openGroup("What you've finished");
  expect(screen.queryByRole("button", { name: /^Remove / })).toBeNull();
  expect(ui.combo()).toHaveValue("");
  expect(ui.startQ()).toHaveValue("AU");
  expect(ui.startY()).toHaveValue("2026");
  expect(ui.gradQ()).toHaveValue("SP");
  expect(ui.gradY()).toHaveValue("2030");
  expect(ui.summer()).not.toBeChecked();
  expect(ui.maxCredits()).toHaveValue("15");
  expect(ui.total()).toHaveValue(null);
  await openAdvanced(user);
  expect(ui.area("English Composition")).toHaveValue(null);
  expect(ui.area("Diversity")).toHaveValue(null);
  if (id === "hcde") {
    expect(admission()).toHaveValue("other");
    expect(selectIn(START_Q)).toBeNull();
  } else {
    expect(admission()).toBeNull();
    expect(selectIn(START_Q)).toHaveValue("CSE 121");
  }
}

/** The plan body an untouched form sends for this major. */
const defaultBody = (id: Id) => ({
  start: "AU2026",
  graduate_by: "SP2030",
  completed: [],
  max_credits: 15,
  include_summer: false,
  major: id,
  ...(id === "cs" ? { starting_points: { programming: "CSE 121" } } : { admission: "other" }),
});

/** Every part of the page is used: a chat exchange, form changes, a completed course, a plan. */
async function useEverything(user: User) {
  await send(user, "old question");
  await waitFor(() => expect(logText()).toContain("old answer"));
  fireEvent.change(box(), { target: { value: "old draft" } });
  await goTo(user, "Plan");
  await pick(user, "cse 121", "CSE 121");
  setNum(ui.maxCredits(), 18);
  await user.click(ui.summer());
  setNum(ui.total(), 30);
  await openAdvanced(user);
  setNum(ui.area("English Composition"), 5);
  setNum(ui.area("Diversity"), 3);
  await user.selectOptions(ui.startQ(), "WI");
  await user.selectOptions(ui.startY(), "2027");
  await user.selectOptions(ui.gradQ(), "AU");
  await user.selectOptions(ui.gradY(), "2031");
  if (admission()) await user.selectOptions(admission()!, "admitted");
  else {
    await user.selectOptions(selectIn(START_Q)!, "CSE 123");
  }
  await build(user);
  expect(planHeading()).not.toBeNull();
}
const usedOpts: ApiOpts = { ask: () => okStream(chatReply("old answer")) };

// ---------- tests ----------

describe("AC-9 title and first load", () => {
  it("AC-9 the heading is UW Advisor", async () => {
    await openAt("cs");
    expect(screen.getByRole("heading", { level: 1, name: "UW Advisor" })).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("UW CS Advisor");
  });

  it("AC-9 loads /majors once, with GET", async () => {
    const { api } = await openAt("cs");
    const calls = (api.fn.mock.calls as any[][]).filter((c) => String(c[0]) === `${BASE}/majors`);
    expect(calls).toHaveLength(1);
    expect(String(calls[0][1]?.method ?? "GET").toUpperCase()).toBe("GET");
    expect(api.urls()).not.toContain(`${BASE}/starting-points`);
  });

  it("AC-9 with no major shows only the question and a button per major, no tabs", async () => {
    const { api } = await open("");
    expect(await screen.findByRole("heading", { name: QUESTION })).toBeInTheDocument();
    expect(screen.getAllByRole("button").map((b) => norm(b))).toEqual([
      "Computer Science",
      "Human Centered Design & Engineering",
    ]);
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("region", { name: "Chat" })).toBeNull();
    expect(screen.queryByRole("form", { name: "Plan settings" })).toBeNull();
    expect(params().get("major")).toBeNull();
    expect(api.posts()).toHaveLength(0);
  });

  it.each(["cs", "hcde"] as Id[])(
    "AC-9 choosing %s opens it, puts it in the address with replaceState, without a dialog",
    async (id) => {
      const { user } = await open("");
      const push = vi.spyOn(window.history, "pushState");
      const replace = vi.spyOn(window.history, "replaceState");
      const length = window.history.length;
      await user.click(await screen.findByRole("button", { name: MAJORS[id].title }));
      await flush();
      expect(dialog()).toBeNull();
      expect(screen.queryByRole("heading", { name: QUESTION })).toBeNull();
      expectOn(id);
      expect(replace).toHaveBeenCalled();
      expect(push).not.toHaveBeenCalled();
      expect(window.history.length).toBe(length);
      expect(tab("Chat")).toHaveAttribute("aria-current", "page");
      expectEmptyChat(id);
    },
  );

  it.each(["cs", "hcde"] as Id[])("AC-9 opens directly with ?major=%s", async (id) => {
    await openAt(id);
    expect(screen.queryByRole("heading", { name: QUESTION })).toBeNull();
    expectOn(id);
    expectEmptyChat(id);
  });

  it("AC-9 the Major dropdown lists the short names and is above both tabs", async () => {
    const { user } = await openAt("cs");
    const options = within(majorSelect()).getAllByRole("option") as HTMLOptionElement[];
    expect(options.map((o) => norm(o))).toEqual(["CS", "HCDE"]);
    expect(options.map((o) => o.value)).toEqual(["cs", "hcde"]);
    const before = (b: Element) =>
      Boolean(majorSelect().compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(before(chat())).toBe(true);
    expect(majorSelect().closest("[hidden]")).toBeNull();
    await goTo(user, "Plan");
    expect(before(screen.getByRole("form", { name: "Plan settings" }))).toBe(true);
    expect(majorSelect().closest("[hidden]")).toBeNull();
  });
});

describe("single major", () => {
  it.each([
    ["no parameter", "", "cs"],
    ["no parameter", "", "hcde"],
    ["an unknown major", "?major=xyz", "cs"],
  ] as [string, string, Id][])(
    "with only one major and %s it is chosen automatically (%s %s)",
    async (_n, search, id) => {
      await open(search, { majors: [MAJORS[id]] });
      await screen.findByRole("combobox", { name: "Major" });
      expect(screen.queryByRole("heading", { name: QUESTION })).toBeNull();
      expectOn(id);
      expect(within(majorSelect()).getAllByRole("option").map((o) => norm(o))).toEqual([
        MAJORS[id].short,
      ]);
      expectEmptyChat(id);
    },
  );
});

describe("AC-20 unknown or empty major", () => {
  it.each(["?major=xyz", "?major="])("AC-20 %s shows the choice", async (search) => {
    await open(search);
    expect(await screen.findByRole("heading", { name: QUESTION })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: CS_MAJOR.title })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: HCDE_MAJOR.title })).toBeInTheDocument();
    expect(screen.queryByRole("navigation")).toBeNull();
  });

  it.each(["?a=1&major=xyz&b=two", "?a=1&major=&b=two", "?a=1&b=two"])(
    "AC-20 other parameters are kept after choosing and switching (%s)",
    async (search) => {
      const { user } = await open(search);
      await user.click(await screen.findByRole("button", { name: HCDE_MAJOR.title }));
      await flush();
      const expectKept = (id: Id) => {
        expect(params().get("a")).toBe("1");
        expect(params().get("b")).toBe("two");
        expect(params().getAll("major")).toEqual([id]);
      };
      expectKept("hcde");
      await choose(user, "cs");
      expectKept("cs");
    },
  );

  it("AC-20 other parameters are kept when opening with a valid major", async () => {
    await open("?a=1&major=hcde");
    await screen.findByRole("combobox", { name: "Major" });
    expect(params().get("a")).toBe("1");
    expect(params().get("major")).toBe("hcde");
  });
});

describe("AC-23 /majors fails", () => {
  it.each(["reject", "http500"] as const)(
    "AC-23 %s: message and Try again, which works",
    async (kind) => {
      const { api, user } = await open("", {
        majors: (i) => {
          if (i > 0) return okJson({ majors: [CS_MAJOR, HCDE_MAJOR] });
          if (kind === "reject") return Promise.reject(new TypeError("Failed to fetch"));
          return jsonResponse(500, { error: "boom", message: "boom" });
        },
      });
      expect(await screen.findByText(NETWORK_MSG)).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: QUESTION })).toBeNull();
      expect(screen.queryByRole("navigation")).toBeNull();
      await user.click(screen.getByRole("button", { name: "Try again" }));
      await flush();
      expect(await screen.findByRole("heading", { name: QUESTION })).toBeInTheDocument();
      expect(screen.queryByText(NETWORK_MSG)).toBeNull();
      expect(api.urls().filter((u) => u === `${BASE}/majors`)).toHaveLength(2);
      await user.click(screen.getByRole("button", { name: HCDE_MAJOR.title }));
      await flush();
      expectOn("hcde");
    },
  );

  it("AC-23 with ?major=hcde, Try again opens that major", async () => {
    const { user } = await open("?major=hcde", {
      majors: (i) =>
        i === 0
          ? Promise.reject(new TypeError("Failed to fetch"))
          : okJson({ majors: [CS_MAJOR, HCDE_MAJOR] }),
    });
    expect(await screen.findByText(NETWORK_MSG)).toBeInTheDocument();
    expect(params().get("major")).toBe("hcde");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await flush();
    expectOn("hcde");
    expectEmptyChat("hcde");
  });
});

describe("requests carry the chosen major", () => {
  it.each(["cs", "hcde"] as Id[])("contract: typed, example and retried chat messages (%s)",
    async (id) => {
      const { api, user } = await openAt(id, {
        ask: (_b, i) => (i === 1 ? jsonResponse(500, {}) : okStream(chatReply(`answer-${i}.`))),
      });
      await user.click(example(MAJORS[id].examples[1])!);
      await flush();
      await send(user, "typed");
      await user.click(retry()!);
      await flush();
      const history = [
        { role: "user", content: MAJORS[id].examples[1] },
        { role: "assistant", content: "answer-0." },
      ];
      expect(api.urls().filter((u) => u.endsWith("/ask/stream"))).toHaveLength(3);
      expect(api.bodies()).toEqual([
        { question: MAJORS[id].examples[1], major: id },
        { question: "typed", history, major: id },
        { question: "typed", history, major: id },
      ]);
    });

  // redesign, section 8: the raise button is gone, the site asks for 16 to 20 by itself
  it.each(["cs", "hcde"] as Id[])("contract: plan, credit search and Graduate later (%s)", async (id) => {
    const { api, user } = await openAt(id, { plan: () => okJson(INFEASIBLE) });
    await goTo(user, "Plan");
    await build(user);
    await screen.findByText("It doesn't fit with 20 credits per quarter either.");
    await user.click(screen.getByRole("button", { name: "Graduate one quarter later" }));
    await posted(api, 12);
    const limits = [15, 16, 17, 18, 19, 20];
    expect(api.bodies()).toEqual([
      ...limits.map((n) => ({ ...defaultBody(id), max_credits: n })),
      ...limits.map((n) => ({ ...defaultBody(id), max_credits: n, graduate_by: "AU2030" })),
    ]);
  });

  it.each(DIRECTIONS)(
    "AC-10 %s to %s: the next chat and plan requests carry the new major and nothing old",
    async (from, to) => {
      const { api, user } = await openAt(from, usedOpts);
      await useEverything(user);
      await confirmSwitch(user, to);
      await build(user);
      await goTo(user, "Chat");
      await send(user, "new question");
      const bodies = api.bodies();
      expect(bodies).toHaveLength(4);
      expect(bodies[0].major).toBe(from);
      expect(bodies[1].major).toBe(from);
      expect(bodies[2]).toEqual(defaultBody(to));
      expect(bodies[3]).toEqual({ question: "new question", major: to });
    },
  );
});

describe("AC-10 switching asks, then clears", () => {
  it.each(DIRECTIONS)("AC-10 %s to %s: the dialog's text and buttons", async (from, to) => {
    const { user } = await openAt(from, usedOpts);
    await send(user, "old question");
    await choose(user, to);
    const d = dialog() as HTMLElement;
    expect(d).not.toBeNull();
    expect(norm(d)).toContain(confirmText(to));
    expect(within(d).getAllByRole("button").map((b) => norm(b)).sort()).toEqual(
      ["Cancel", "Switch"],
    );
    // nothing has changed yet
    expect(params().get("major")).toBe(from);
    expect(logText()).toContain("old answer");
  });

  it.each(DIRECTIONS)(
    "AC-10 %s to %s from the Plan tab: form, completed courses, results and chat are empty",
    async (from, to) => {
      const { user } = await openAt(from, usedOpts);
      await useEverything(user);
      await confirmSwitch(user, to);
      expectOn(to);
      expect(tab("Plan")).toHaveAttribute("aria-current", "page");
      await expectFreshPlan(user, to);
      await goTo(user, "Chat");
      expectEmptyChat(to);
    },
  );

  it.each(DIRECTIONS)(
    "AC-10 %s to %s from the Chat tab: the tab stays open and everything is empty",
    async (from, to) => {
      const { user } = await openAt(from, usedOpts);
      await useEverything(user);
      await goTo(user, "Chat");
      fireEvent.change(box(), { target: { value: "old draft" } });
      await confirmSwitch(user, to);
      expectOn(to);
      expect(tab("Chat")).toHaveAttribute("aria-current", "page");
      expect(screen.queryByRole("form", { name: "Plan settings" })).toBeNull();
      expectEmptyChat(to);
      await goTo(user, "Plan");
      await expectFreshPlan(user, to);
    },
  );

  it("AC-10 switching there and back does not bring anything back", async () => {
    const { api, user } = await openAt("cs", usedOpts);
    await useEverything(user);
    await confirmSwitch(user, "hcde");
    await choose(user, "cs"); // nothing used since the switch: no dialog
    expect(dialog()).toBeNull();
    expectOn("cs");
    await expectFreshPlan(user, "cs");
    await goTo(user, "Chat");
    expectEmptyChat("cs");
    await send(user, "again");
    expect(api.bodies().at(-1)).toEqual({ question: "again", major: "cs" });
  });

  it("AC-10 an error from the old major is cleared", async () => {
    const { user } = await openAt("cs", {
      ask: () => Promise.reject(new TypeError("down")),
      plan: () => jsonResponse(422, { error: "invalid_input", message: "old plan error" }),
    });
    await send(user, "old question");
    await goTo(user, "Plan");
    await build(user);
    expect(norm(ui.results())).toContain("old plan error");
    await confirmSwitch(user, "hcde");
    expect(document.body.textContent).not.toContain("old plan error");
    await goTo(user, "Chat");
    expect(document.body.textContent).not.toContain(NETWORK_MSG);
    expectEmptyChat("hcde");
  });
});

describe("AC-10 late answers from the old major", () => {
  const cite = { n: 1, kind: "tool", id: "t", title: "Old source", source: null };

  it.each(
    DIRECTIONS.flatMap(([from, to]) =>
      ([
        ["before any line", []],
        ["during a status", [{ type: "status", stage: "plan" }]],
        ["while text grows", [{ type: "delta", text: "OLD partial [1]" }]],
      ] as [string, unknown[]][]).map(([when, lines]) => [from, to, when, lines] as const),
    ),
  )("AC-10 %s to %s %s: the request is aborted", async (from, to, _when, lines) => {
    const stream = liveStream();
    const { api, user } = await openAt(from, {
      ask: (_b, i, init) => (i === 0 ? stream.respond(init) : okStream(chatReply("new answer"))),
    });
    await send(user, "old question");
    await flush(() => lines.forEach((l) => stream.line(l)));
    expect(stream.signal()).toBeDefined();
    expect(stream.signal()!.aborted).toBe(false);
    await confirmSwitch(user, to);
    expect(stream.signal()!.aborted).toBe(true);
    expectEmptyChat(to);
    await send(user, "new question");
    expect(api.bodies()[1]).toEqual({ question: "new question", major: to });
    expect(logText()).toContain("new answer");
    expect(logText()).not.toContain("OLD");
  });

  it.each(DIRECTIONS)(
    "AC-10 %s to %s: lines from a stream that ignores the abort never appear",
    async (from, to) => {
      const stream = liveStream({ honorAbort: false });
      const { api, user } = await openAt(from, {
        ask: (_b, i, init) => (i === 0 ? stream.respond(init) : okStream(chatReply("new answer"))),
      });
      await send(user, "old question");
      await flush(() => stream.line({ type: "delta", text: "OLD partial [1]" }));
      await confirmSwitch(user, to);
      await flush(() => {
        stream.line({ type: "delta", text: " OLD more" });
        stream.line({ type: "done", result: chatReply("OLD FINAL [1]", { citations: [cite] }) });
        stream.close();
      });
      expectEmptyChat(to);
      expect(document.body.textContent).not.toMatch(/OLD|Old source/);
      await send(user, "new question");
      await send(user, "third");
      expect(api.bodies()[2].history).toEqual([
        { role: "user", content: "new question" },
        { role: "assistant", content: "new answer" },
      ]);
      expect(logText()).not.toMatch(/OLD|old question/);
    },
  );

  it.each(DIRECTIONS)(
    "AC-10 %s to %s: a response that had not started yet never appears",
    async (from, to) => {
      const d = deferred<Response>();
      let signal: AbortSignal | undefined;
      const { user } = await openAt(from, {
        ask: (_b, _i, init) => {
          signal = init.signal ?? undefined;
          return d.promise;
        },
      });
      await send(user, "old question");
      await confirmSwitch(user, to);
      expect(signal?.aborted).toBe(true);
      await flush(() => d.resolve(okStream(chatReply("OLD LATE"))));
      expectEmptyChat(to);
      expect(document.body.textContent).not.toContain("OLD LATE");
    },
  );

  it("AC-10 a late failure from the old major shows no error", async () => {
    let reject!: (e: unknown) => void;
    const p = new Promise<Response>((_, r) => (reject = r));
    const { user } = await openAt("cs", { ask: () => p });
    await send(user, "old question");
    await confirmSwitch(user, "hcde");
    await flush(() => reject(new TypeError("down")));
    expect(document.body.textContent).not.toContain(NETWORK_MSG);
    expectEmptyChat("hcde");
  });

  it.each(DIRECTIONS)(
    "AC-10 %s to %s: a plan that arrives late never appears",
    async (from, to) => {
      const d = deferred<Response>();
      const { user } = await openAt(from, { plan: () => d.promise });
      await goTo(user, "Plan");
      setNum(ui.maxCredits(), 18);
      await build(user);
      await confirmSwitch(user, to);
      await flush(() => d.resolve(okJson(feasible(PLAN_A))));
      await expectFreshPlan(user, to);
      expect(ui.build()).toBeEnabled();
    },
  );
});

describe("AC-10 / AC-22 Cancel and Escape change nothing", () => {
  const dismiss = {
    Cancel: (user: User) => answerDialog(user, "Cancel"),
    Escape: async (user: User) => {
      await user.keyboard("{Escape}");
      await flush();
    },
  };
  const HOWS = ["Cancel", "Escape"] as const;

  it.each(HOWS.flatMap((how) => DIRECTIONS.map(([f, t]) => [how, f, t] as const)))(
    "AC-10 %s (%s to %s) keeps chat, form, results, address and tab",
    async (how, from, to) => {
      const { api, user } = await openAt(from, usedOpts);
      await useEverything(user);
      const results = norm(ui.results());
      const requests = api.fn.mock.calls.length;
      await choose(user, to);
      expect(dialog()).not.toBeNull();
      await dismiss[how](user);
      expect(dialog()).toBeNull();
      expectOn(from);
      expect(api.fn.mock.calls.length).toBe(requests);
      expect(tab("Plan")).toHaveAttribute("aria-current", "page");
      expect(norm(ui.results())).toBe(results);
      openGroup("What you've finished");
      expect(screen.getByRole("button", { name: "Remove CSE 121" })).toBeInTheDocument();
      expect(ui.maxCredits()).toHaveValue("18");
      expect(ui.summer()).toBeChecked();
      expect(ui.total()).toHaveValue(30);
      expect(ui.area("English Composition")).toHaveValue(5);
      expect(ui.area("Diversity")).toHaveValue(3);
      expect(ui.startQ()).toHaveValue("WI");
      expect(ui.startY()).toHaveValue("2027");
      expect(ui.gradQ()).toHaveValue("AU");
      expect(ui.gradY()).toHaveValue("2031");
      if (from === "hcde") expect(admission()).toHaveValue("admitted");
      await goTo(user, "Chat");
      expect(logText()).toContain("old question");
      expect(logText()).toContain("old answer");
      expect(box()).toHaveValue("old draft");
    },
  );

  it.each(HOWS)("AC-22 %s keeps an answer that is still arriving", async (how) => {
    const stream = liveStream();
    const { user } = await openAt("cs", { ask: (_b, _i, init) => stream.respond(init) });
    await send(user, "my question");
    await flush(() => stream.line({ type: "delta", text: "First half [1]" }));
    await choose(user, "hcde");
    await dismiss[how](user);
    expect(dialog()).toBeNull();
    expect(stream.signal()!.aborted).toBe(false);
    await flush(() => {
      stream.line({ type: "delta", text: " second half" });
      stream.line({ type: "done", result: chatReply("First half [1] second half") });
      stream.close();
    });
    expect(logText()).toContain("First half [1] second half");
    expect(retry()).toBeNull();
    expectOn("cs");
  });

  it("AC-22 an answer that finishes while the dialog is open is kept after Cancel", async () => {
    const d = deferred<Response>();
    const { user } = await openAt("cs", { ask: () => d.promise });
    await send(user, "my question");
    await choose(user, "hcde");
    await flush(() => d.resolve(okStream(chatReply("arrived meanwhile"))));
    await dismiss.Cancel(user);
    expect(logText()).toContain("arrived meanwhile");
  });

  it("AC-10 after Cancel the dialog is asked again", async () => {
    const { user } = await openAt("cs", usedOpts);
    await send(user, "old question");
    await choose(user, "hcde");
    await dismiss.Cancel(user);
    await confirmSwitch(user, "hcde");
    expectOn("hcde");
  });
});

describe("AC-10 each kind of use asks first", () => {
  const onPlan = (change: (user: User) => unknown) => async (user: User) => {
    await goTo(user, "Plan");
    await change(user);
    await flush();
  };
  const select = (get: () => HTMLElement, value: string) =>
    onPlan((user) => user.selectOptions(get(), value));

  const USES: [string, Id, (user: User) => Promise<unknown>][] = [
    ["a typed message was sent", "cs", (user) => send(user, "hello")],
    ["an example was sent", "cs", async (user) => {
      await user.click(example(CS_MAJOR.examples[1])!);
      await flush();
    }],
    ["a plan was built from an untouched form", "cs", onPlan((user) => build(user))],
    ["a plan was built (HCDE)", "hcde", onPlan((user) => build(user))],
    ["max credits changed", "cs", onPlan(() => setNum(ui.maxCredits(), 18))],
    ["summer ticked", "cs", onPlan((user) => user.click(ui.summer()))],
    ["start quarter changed", "cs", select(() => ui.startQ(), "WI")],
    ["start year changed", "cs", select(() => ui.startY(), "2027")],
    ["graduation quarter changed", "cs", select(() => ui.gradQ(), "AU")],
    ["graduation year changed", "cs", select(() => ui.gradY(), "2031")],
    ["a completed course added", "cs", onPlan((user) => pick(user, "cse 121", "CSE 121"))],
    ["total credits entered", "cs", onPlan(() => setNum(ui.total(), 30))],
    ["an area entered", "cs", onPlan(async (user) => {
      await openAdvanced(user);
      setNum(ui.area("Diversity"), 3);
    })],
    ["starting course changed", "cs", select(
      () => selectIn(START_Q)!,
      "CSE 123",
    )],
    ["admission changed", "hcde", select(() => admission()!, "admitted")],
  ];

  it.each(USES)("AC-10 %s (%s): dialog", async (_n, from, use) => {
    const { user } = await openAt(from);
    await use(user);
    const to: Id = from === "cs" ? "hcde" : "cs";
    await choose(user, to);
    expect(dialog()).not.toBeNull();
    expect(norm(dialog())).toContain(confirmText(to));
    expectOn(from);
  });
});

describe("AC-21 nothing to lose, or the same major", () => {
  it.each(DIRECTIONS)("AC-21 %s to %s with nothing used switches at once", async (from, to) => {
    const { api, user } = await openAt(from);
    await choose(user, to);
    expect(dialog()).toBeNull();
    expectOn(to);
    expect(tab("Chat")).toHaveAttribute("aria-current", "page");
    expectEmptyChat(to);
    await goTo(user, "Plan");
    await expectFreshPlan(user, to);
    expect(api.posts()).toHaveLength(0);
  });

  it("AC-21 looking around is not use, and the Plan tab stays open", async () => {
    const { user } = await openAt("cs");
    await goTo(user, "Plan");
    await user.click(ui.advanced());
    await user.type(ui.combo(), "cse"); // nothing picked
    await choose(user, "hcde");
    expect(dialog()).toBeNull();
    expectOn("hcde");
    expect(tab("Plan")).toHaveAttribute("aria-current", "page");
    await expectFreshPlan(user, "hcde");
  });

  it.each(["cs", "hcde"] as Id[])(
    "AC-21 choosing %s again does nothing, even after use",
    async (id) => {
      const { api, user } = await openAt(id, usedOpts);
      await useEverything(user);
      const requests = api.fn.mock.calls.length;
      const results = norm(ui.results());
      await choose(user, id);
      expect(dialog()).toBeNull();
      expectOn(id);
      expect(api.fn.mock.calls.length).toBe(requests);
      expect(norm(ui.results())).toBe(results);
      expect(ui.maxCredits()).toHaveValue("18");
      await goTo(user, "Chat");
      expect(logText()).toContain("old answer");
    },
  );

  it("AC-21 choosing the current major again keeps an arriving answer", async () => {
    const stream = liveStream();
    const { user } = await openAt("cs", { ask: (_b, _i, init) => stream.respond(init) });
    await send(user, "my question");
    await choose(user, "cs");
    expect(dialog()).toBeNull();
    expect(stream.signal()!.aborted).toBe(false);
    await flush(() => {
      stream.line({ type: "done", result: chatReply("still here") });
      stream.close();
    });
    expect(logText()).toContain("still here");
  });
});

describe("chat for each major", () => {
  it.each(["cs", "hcde"] as Id[])(
    "contract: %s heading, examples and advising link come from /majors",
    async (id) => {
      const { user } = await openAt(id, {
        ask: () =>
          okStream(chatReply("I can't answer that.", {
            status: "refused", refused: true, refusal_reason: "llm",
          })),
      });
      expectEmptyChat(id);
      await send(user, "question");
      const link = within(chat()).getByRole("link", { name: MAJORS[id].advising.label });
      expect(link).toHaveAttribute("href", MAJORS[id].advising.url);
    },
  );

  it("contract: heading and examples are not fixed in the page", async () => {
    const custom = {
      ...HCDE_MAJOR,
      short: "ZZ",
      examples: ["first zz example", "second zz example", "third zz example"],
      advising: { label: "Contact ZZ advising", url: "https://example.edu/zz" },
    };
    const { user } = await openAt("hcde", {
      majors: [CS_MAJOR, custom],
      ask: () =>
        okStream(chatReply("No.", { status: "refused", refused: true, refusal_reason: "llm" })),
    });
    expect(
      within(chat()).getByRole("heading", { name: "Ask about your ZZ degree" }),
    ).toBeInTheDocument();
    for (const e of custom.examples) expect(example(e)).toBeEnabled();
    await send(user, "question");
    expect(within(chat()).getByRole("link", { name: "Contact ZZ advising" })).toHaveAttribute(
      "href", "https://example.edu/zz",
    );
  });

  it.each([
    ["cs", "This chat is about CS. I can also help with HCDE: choose it at the top of the page."],
    ["hcde", "This chat is about HCDE. I can also help with CS: choose it at the top of the page."],
  ] as [Id, string][])(
    "contract: an other_major reply in %s is a normal message, with no adviser box",
    async (id, text) => {
      const { user } = await openAt(id, {
        ask: () =>
          okStream(chatReply(text, {
            status: "refused", refused: true, refusal_reason: "other_major",
          })),
      });
      await send(user, "plan for the other major");
      expect(logText()).toContain(text);
      expect(logText()).not.toContain(ADVISER);
      expect(within(chat()).queryByRole("link")).toBeNull();
      expect(retry()).toBeNull();
      // it does not switch by itself
      expectOn(id);
    },
  );
});

describe("AC-11 admission dropdown and areas", () => {
  it("AC-11 HCDE shows the question, the labels in order and the default", async () => {
    const { user } = await openAt("hcde");
    await goTo(user, "Plan");
    const el = admission()!;
    expect(el).not.toBeNull();
    expect(screen.getByRole("form", { name: "Plan settings" })).toContainElement(el);
    expect(within(el).getAllByRole("option").map((o) => norm(o))).toEqual(
      HCDE_MAJOR.admission.options.map((o) => o.label),
    );
    expect(el).toHaveValue("other");
  });

  it.each(["admitted", "engineering", "other"])("AC-11 %s is sent as admission", async (path) => {
    const { api, user } = await openAt("hcde");
    await goTo(user, "Plan");
    await user.selectOptions(admission()!, path);
    await build(user);
    expect(api.bodies()[0].admission).toBe(path);
  });

  it("AC-11 the default comes from /majors, not from the first option", async () => {
    const major = {
      ...HCDE_MAJOR, admission: { ...HCDE_MAJOR.admission, default: "engineering" },
    };
    const { api, user } = await openAt("hcde", { majors: [CS_MAJOR, major] });
    await goTo(user, "Plan");
    expect(admission()).toHaveValue("engineering");
    await build(user);
    expect(api.bodies()[0].admission).toBe("engineering");
  });

  it("AC-11 CS has no admission dropdown and sends no admission", async () => {
    const { api, user } = await openAt("cs");
    await goTo(user, "Plan");
    expect(admission()).toBeNull();
    await build(user);
    expect("admission" in api.bodies()[0]).toBe(false);
  });

  const ALL_AREAS = [...new Set([...CS_AREAS, ...HCDE_AREAS].map((a) => a.name))];
  it.each([
    ["cs", CS_AREAS.map((a) => a.name)],
    ["hcde", HCDE_AREAS.map((a) => a.name)],
  ] as [Id, string[]][])("contract: Advanced for %s shows only its areas", async (id, shown) => {
    const { user } = await openAt(id);
    await goTo(user, "Plan");
    await openAdvanced(user);
    for (const label of ALL_AREAS) {
      const found = screen.queryByRole("spinbutton", { name: label });
      if (shown.includes(label)) expect(found, label).not.toBeNull();
      else expect(found, label).toBeNull();
    }
  });
});

describe("AC-11 / AC-25 notes under the plan", () => {
  const OVERLAP = { course: "CSE 311", with: "MATH 136" };
  const OVERLAP_NOTE =
    "CSE 311 overlaps with MATH 136. UW doesn't give full credit for both, so check with an adviser whether you need both.";
  const opens = (value: string | null) => ({ path: "other", assumed: false, opens: value });

  async function show(id: Id, extra: object, majors?: unknown[]) {
    const { user } = await openAt(id, {
      majors, plan: () => okJson(feasible({ ...PLAN_A, ...extra })),
    });
    await goTo(user, "Plan");
    await build(user);
    expect(planHeading()).not.toBeNull();
    return norm(ui.results());
  }

  function expectNotes(text: string, want: { opens?: boolean; suggested?: boolean; draft?: boolean }) {
    const check = (fragment: string, full: string, on = false) => {
      if (on) expect(text).toContain(full);
      else expect(text).not.toContain(fragment);
    };
    check("assumes you're admitted", OPENS_NOTE, want.opens);
    check("courses are suggestions", SUGGESTED_NOTE, want.suggested);
    check("plans are a draft", DRAFT_NOTE, want.draft);
  }

  // redesign, section 9: draft, admission, then overlaps; suggestions are in "More about this plan"
  it("AC-11 all three notes and the overlap note, outside the table, in the new order", async () => {
    const t = await show("hcde", {
      overlaps: [OVERLAP],
      admission: opens("AU2027"),
      suggested: ["MATH 124", "STAT 220"],
    });
    expectNotes(t, { opens: true, suggested: true, draft: true });
    const at = [DRAFT_NOTE, OPENS_NOTE, OVERLAP_NOTE, SUGGESTED_NOTE].map((s) => t.indexOf(s));
    expect(at.every((n) => n >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    const table = within(ui.results()).getByRole("table");
    for (const note of [OPENS_NOTE, SUGGESTED_NOTE, DRAFT_NOTE]) {
      const el = within(ui.results()).getByText(note);
      expect(table.contains(el)).toBe(false);
    }
  });

  it("AC-11 only the admission note besides the draft note", async () => {
    expectNotes(await show("hcde", { admission: opens("AU2027") }), { opens: true, draft: true });
  });

  it("AC-11 the admission note names the quarter from the plan", async () => {
    const t = await show("hcde", { admission: opens("WI2028") });
    expect(t).toContain(
      "This plan assumes you're admitted for Winter 2028. That's the earliest possible, and it isn't guaranteed.",
    );
  });

  it("AC-11 only the suggested note, keeping the order of the list", async () => {
    const t = await show("hcde", { suggested: ["STAT 220", "MATH 124"] });
    expect(t).toContain(
      "These courses are suggestions, and others count too: STAT 220, MATH 124.",
    );
    expect(t).not.toContain("assumes you're admitted");
  });

  it("AC-25 opens null and no suggested: neither note", async () => {
    expectNotes(await show("hcde", { admission: opens(null) }), { draft: true });
  });

  it("AC-25 no admission and no suggested: neither note", async () => {
    expectNotes(await show("hcde", {}), { draft: true });
  });

  it("AC-25 a CS plan has none of the three notes", async () => {
    expectNotes(await show("cs", {}), {});
  });

  it("AC-11 the draft note follows the major's draft flag", async () => {
    const t = await show("hcde", {}, [CS_MAJOR, { ...HCDE_MAJOR, draft: false }]);
    expectNotes(t, {});
  });

  it.each(["cs", "hcde"] as Id[])("contract: ignored courses text (%s)", async (id) => {
    const t = await show(id, { ignored_completed: ["ENGL 131"] });
    expect(t).toContain("Not in our course list, ignored: ENGL 131");
    expect(t).not.toContain("Not in the CS course list");
  });
});

// ---------- AC-26: requirement names come from the major's `areas` ----------

const SLOTS = ["C", "W", "AoI", "ELECTIVE", "ELECTIVE", "XYZ"];
const NAMED_PLAN = {
  ...PLAN_A,
  quarters: [{ term: "AU2026", courses: ["CSE 121"], slots: SLOTS, credits: 30 }],
  total_credits: 30,
};
const SHOWN: Record<Id, string[]> = {
  cs: [
    "English Composition", "Additional Writing", "Areas of Inquiry (any of A&H, SSc, NSc)",
    "Free elective", "Free elective", "XYZ",
  ],
  hcde: [
    "English Composition", "Writing", "Additional Arts and Humanities or Social Sciences",
    "Free elective", "Free elective", "XYZ",
  ],
};

/** The "Gen-ed and electives" cell of the only quarter, and the downloaded CSV. */
async function planAndCsv(user: User) {
  const create = vi.fn((_b: Blob) => "blob:mock-url");
  (URL as any).createObjectURL = create;
  (URL as any).revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  try {
    await build(user);
    const row = within(ui.results()).getAllByRole("row")[1];
    const cell = row.querySelectorAll("td,th")[2];
    await user.click(screen.getByRole("button", { name: "Download CSV" }));
    return { cell: norm(cell), csv: await readBlob(create.mock.calls.at(-1)![0]) };
  } finally {
    delete (URL as any).createObjectURL;
    delete (URL as any).revokeObjectURL;
  }
}

const csvOf = (names: string[]) => {
  const joined = names.join("; ");
  const field = joined.includes(",") ? `"${joined}"` : joined;
  return (
    "Quarter,Courses,Gen-ed and electives,Credits\n" +
    `Autumn 2026,CSE 121,${field},30\nTotal,,,30`
  );
};

/** Each name once per slot, in slot order. */
function expectInOrder(text: string, names: string[]) {
  let at = 0;
  for (const name of names) {
    const found = text.indexOf(name, at);
    expect(found, `"${name}" after position ${at} in "${text}"`).toBeGreaterThanOrEqual(0);
    at = found + name.length;
  }
}

async function expectNames(user: User, id: Id) {
  await openAdvanced(user);
  const areas = id === "cs" ? CS_AREAS : HCDE_AREAS;
  for (const a of areas) expect(screen.getByRole("spinbutton", { name: a.name })).toBeVisible();
  // total, then one field per area of this major (max credits is a slider)
  expect(screen.getAllByRole("spinbutton")).toHaveLength(1 + areas.length);
  const { cell, csv } = await planAndCsv(user);
  // redesign, section 9: equal gen-eds are joined in the table; the CSV keeps each
  expectInOrder(cell, [...new Set(SHOWN[id])]);
  expect(cell).toContain("Free elective ×2");
  if (id === "hcde") {
    expect(cell).not.toContain("Areas of Inquiry");
    expect(cell).not.toContain("Additional Writing");
  } else {
    expect(cell).not.toContain("Additional Arts and Humanities or Social Sciences");
  }
  expect(csv).toBe(csvOf(SHOWN[id]));
}

describe("AC-26 requirement names", () => {
  const opts: ApiOpts = { plan: () => okJson(feasible(NAMED_PLAN)) };

  it.each(["cs", "hcde"] as Id[])("AC-26 %s: Advanced, plan table and CSV", async (id) => {
    const { user } = await openAt(id, opts);
    await goTo(user, "Plan");
    await expectNames(user, id);
  });

  it.each(DIRECTIONS)(
    "AC-26 %s to %s and back: the names follow the chosen major",
    async (from, to) => {
      const { user } = await openAt(from, opts);
      await goTo(user, "Plan");
      await expectNames(user, from);
      await confirmSwitch(user, to);
      await expectNames(user, to);
      await confirmSwitch(user, from);
      await expectNames(user, from);
    },
  );

  const CUSTOM = {
    ...HCDE_MAJOR,
    areas: [
      { code: "W", name: "Zz Writing" },
      { code: "AoI", name: "Zz Breadth" },
    ],
  };

  it("AC-26 the names are the ones /majors sends, a code outside its areas keeps the fixed name", async () => {
    const { user } = await openAt("hcde", { ...opts, majors: [CS_MAJOR, CUSTOM] });
    await goTo(user, "Plan");
    await openAdvanced(user);
    expect(screen.getByRole("spinbutton", { name: "Zz Writing" })).toBeVisible();
    expect(screen.getByRole("spinbutton", { name: "Zz Breadth" })).toBeVisible();
    expect(screen.getAllByRole("spinbutton")).toHaveLength(3); // total and two areas
    const { cell, csv } = await planAndCsv(user);
    // C isn't one of this major's areas, so it gets the fixed name; XYZ is unknown, shown as it is
    const names = [
      "English Composition", "Zz Writing", "Zz Breadth", "Free elective", "Free elective", "XYZ",
    ];
    expectInOrder(cell, [...new Set(names)]);
    expect(cell).toContain("Free elective ×2");
    expect(cell).not.toContain("Additional Writing");
    expect(cell).not.toContain("Areas of Inquiry");
    expect(csv).toBe(csvOf(names));
  });

  it("AC-26 the slots that didn't fit use the major's names (literal reading)", async () => {
    const { user } = await openAt("hcde", {
      plan: () =>
        okJson({ ...INFEASIBLE, unscheduled: [], unscheduled_slots: ["W", "AoI", "ELECTIVE"] }),
    });
    await goTo(user, "Plan");
    await build(user);
    expect(norm(within(ui.results()).getByRole("alert"))).toContain(
      "Writing, Additional Arts and Humanities or Social Sciences, Free elective",
    );
  });
});

// ---------- AC-28: requirement names in the course details ----------

const HCDE_AOI = "Additional Arts and Humanities or Social Sciences";

/** Course details for a course that counts toward `genEd`. */
const detailsWith = (genEd: string[]): ApiOpts => ({
  details: () => okJson({ ...DETAILS_311, gen_ed: genEd }),
});

/** From the Plan tab: build, open CSE 311, return the "Counts toward" line and the dialog text. */
async function countsToward(user: User) {
  await openDetails(user);
  const box = await screen.findByRole("region", { name: "CSE 311 Foundations of Computing I" });
  const line = Array.from(box.querySelectorAll("*")).find((e) => norm(e).startsWith("Counts toward"));
  expect(line, "a 'Counts toward' line").toBeDefined();
  const result = { line: norm(line), all: norm(box) };
  await user.click(within(box).getByRole("button", { name: "Close" }));
  return result;
}

async function detailsFor(id: Id, genEd: string[], opts: ApiOpts = {}) {
  const { user } = await openAt(id, { ...detailsWith(genEd), ...opts });
  await goTo(user, "Plan");
  return countsToward(user);
}

describe("AC-28 course details names", () => {
  it.each([
    ["NSc", "Natural Sciences"],
    ["RSN", "Reasoning"],
    ["AoI", HCDE_AOI],
    ["W", "Writing"],
    ["XYZ", "XYZ"],
  ])("AC-28 HCDE shows %s as %s", async (code, name) => {
    const { line } = await detailsFor("hcde", [code]);
    expect(line).toBe(`Counts toward: ${name}`);
  });

  it("AC-28 HCDE: several codes in order, and no bare NSc or RSN in the dialog", async () => {
    const { line, all } = await detailsFor("hcde", ["NSc", "RSN", "AoI", "XYZ"]);
    expect(line).toBe(`Counts toward: Natural Sciences, Reasoning, ${HCDE_AOI}, XYZ`);
    expect(all).not.toMatch(/\bNSc\b|\bRSN\b|\bAoI\b/);
  });

  it("AC-28 the major's own name comes from /majors", async () => {
    const custom = {
      ...HCDE_MAJOR,
      areas: HCDE_AREAS.map((a) => (a.code === "AoI" ? { ...a, name: "Custom inquiry name" } : a)),
    };
    const { line } = await detailsFor("hcde", ["AoI", "NSc"], { majors: [CS_MAJOR, custom] });
    expect(line).toBe("Counts toward: Custom inquiry name, Natural Sciences");
  });

  it("AC-28 CS shows the same names as before", async () => {
    const { line } = await detailsFor("cs", [...CS_AREAS.map((a) => a.code), "XYZ"]);
    expect(line).toBe(
      "Counts toward: English Composition, Reasoning, Additional Writing, Arts and Humanities, " +
        "Social Sciences, Natural Sciences, Areas of Inquiry (any of A&H, SSc, NSc), Diversity, XYZ",
    );
  });

  it.each(DIRECTIONS)("AC-28 %s to %s: the names follow the chosen major", async (from, to) => {
    const names: Record<Id, string> = {
      cs: "Counts toward: Natural Sciences, Reasoning, Areas of Inquiry (any of A&H, SSc, NSc)",
      hcde: `Counts toward: Natural Sciences, Reasoning, ${HCDE_AOI}`,
    };
    const { user } = await openAt(from, detailsWith(["NSc", "RSN", "AoI"]));
    await goTo(user, "Plan");
    expect((await countsToward(user)).line).toBe(names[from]);
    await confirmSwitch(user, to);
    expect((await countsToward(user)).line).toBe(names[to]);
  });

  it("AC-28 Advanced for HCDE still offers no NSc or RSN, also after the details", async () => {
    const { user } = await openAt("hcde", detailsWith(["NSc", "RSN"]));
    await goTo(user, "Plan");
    const check = () => {
      openGroup("What you've finished");
      for (const name of ["Natural Sciences", "Reasoning", "NSc", "RSN"]) {
        expect(screen.queryByRole("spinbutton", { name }), name).toBeNull();
      }
      for (const a of HCDE_AREAS) expect(ui.area(a.name)).toBeVisible();
      // total, then one field per HCDE area
      expect(screen.getAllByRole("spinbutton")).toHaveLength(1 + HCDE_AREAS.length);
    };
    await openAdvanced(user);
    check();
    await countsToward(user);
    check();
  });
});
