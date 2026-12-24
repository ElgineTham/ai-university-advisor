/** specs/orchestrator.md, section 5 (website). AC ids in test names are from that spec. */
import { act, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../src/App";
import { BASE } from "./fixtures";
import {
  chatReply, deferred, fireEvent, liveStream, mockApi, ndjson, norm, okStream, screen, settle,
  waitFor, within, type ApiOpts, type User,
} from "./helpers";

const THINKING = "Thinking\u2026";
const STAGES: [string, string][] = [
  ["lookup", "Looking that up\u2026"],
  ["plan", "Building your plan\u2026"],
  ["course", "Checking course details\u2026"],
  ["search", "Searching UW sources\u2026"],
  ["write", "Writing your answer\u2026"],
];
const ALL_STATUS = [THINKING, ...STAGES.map(([, m]) => m)];
const NETWORK_MSG = "Can't reach the advisor. Is the API running?";
const SETUP_MSG = "The advisor isn't set up yet. Add an API key on the server.";
const GENERIC_MSG = "Something went wrong. Please try again.";

const status = (stage: string) => ({ type: "status", stage });
const delta = (text: string) => ({ type: "delta", text });
const done = (answer: string, extra: Record<string, unknown> = {}) => ({
  type: "done",
  result: chatReply(answer, extra),
});
const CITE = { n: 1, kind: "tool", id: "t", title: "Course catalog: CSE 332", source: null };

const chat = () => screen.getByRole("region", { name: "Chat" });
const box = () =>
  within(chat()).getByRole("textbox", { name: "Message" }) as HTMLTextAreaElement;
const sendBtn = () => within(chat()).getByRole("button", { name: "Send" });
const log = () => within(chat()).getByRole("log", { name: "Conversation" });
const logText = () => {
  const el = within(chat()).queryByRole("log", { name: "Conversation" });
  return el ? norm(el) : "";
};
const retry = () => within(chat()).queryByRole("button", { name: "Try again" });
const newChat = () => within(chat()).getByRole("button", { name: "New chat" });
const tab = (name: "Chat" | "Plan") =>
  within(screen.getByRole("navigation")).getByRole("button", { name });
/** The status messages now on screen. */
const statusShown = () => {
  const texts = within(chat()).queryAllByRole("status").map((s) => norm(s));
  return ALL_STATUS.filter((m) => texts.some((t) => t.includes(m)));
};
const busy = () => chat().querySelector('[aria-busy="true"]');

async function setup(opts: ApiOpts = {}) {
  const api = mockApi(opts);
  const user = userEvent.setup();
  render(<App />);
  await waitFor(() => {
    if (!api.isCoursesSettled()) throw new Error("courses not requested/settled yet");
  });
  await settle();
  return { api, user };
}

/** Let the page read what was just written. */
async function flush(write: () => void = () => {}) {
  await act(async () => {
    write();
    for (let i = 0; i < 4; i++) await new Promise((r) => setTimeout(r, 0));
  });
}

async function send(user: User, text: string) {
  fireEvent.change(box(), { target: { value: text } });
  await user.click(sendBtn());
  await flush();
}

/** Send one question whose reply the test writes; later requests are answered "next reply". */
async function streaming(opts: { honorAbort?: boolean } = {}) {
  const stream = liveStream(opts);
  const ctx = await setup({
    ask: (_b, i, init) => (i === 0 ? stream.respond(init) : okStream(chatReply("next reply"))),
  });
  await send(ctx.user, "my question");
  const push = (...lines: unknown[]) => flush(() => lines.forEach((l) => stream.line(l)));
  return { ...ctx, stream, push };
}

describe("contract: the request", () => {
  it("posts to /ask/stream with the same JSON body as before", async () => {
    const { api } = await streaming();
    const [url, init] = api.posts()[0];
    expect(String(url)).toBe(`${BASE}/ask/stream`);
    expect(new Headers(init.headers).get("content-type")).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ question: "my question", major: "cs" });
  });
});

describe("AC-10 status, growing answer, sources", () => {
  it("AC-10 starts with Thinking and shows each stage's message in turn", async () => {
    const { push } = await streaming();
    expect(statusShown()).toEqual([THINKING]);
    for (const [stage, message] of STAGES) {
      await push(status(stage));
      expect(statusShown()).toEqual([message]);
    }
  });

  it("contract: an unknown stage changes nothing", async () => {
    const { push } = await streaming();
    await push(status("teleport"));
    expect(statusShown()).toEqual([THINKING]);
    await push(status("plan"), status("teleport"));
    expect(statusShown()).toEqual(["Building your plan\u2026"]);
  });

  it("AC-10 the first delta replaces the status with a busy message that grows", async () => {
    const { push, user, api } = await streaming();
    await push(status("lookup"), status("write"));
    expect(busy()).toBeNull();
    await push(delta("Take **CSE "));
    expect(statusShown()).toEqual([]);
    expect(logText()).toContain("Take");
    expect(busy()).not.toBeNull();
    expect(norm(busy())).toContain("Take");
    expect(norm(busy())).not.toContain("my question");
    fireEvent.change(box(), { target: { value: "draft" } });
    expect(sendBtn()).toBeDisabled();
    await user.click(sendBtn());
    expect(api.posts()).toHaveLength(1);

    await push(delta("311** first [1].\n\n- alpha\n"));
    expect(norm(log().querySelector("strong"))).toBe("CSE 311");
    expect([...log().querySelectorAll("ul li")].map((e) => norm(e))).toContain("alpha");
    expect(logText()).not.toContain("**");
    expect(logText()).not.toContain("Sources");
    expect(sendBtn()).toBeDisabled();
  });

  it("AC-10 done replaces the text with result.answer, adds Sources and re-enables Send",
    async () => {
      const { push, api } = await streaming();
      await push(status("write"), delta("Draft words [1]."));
      await push(done("Final **words** [1].", { citations: [CITE] }));
      await waitFor(() => expect(logText()).toContain("Final words [1]."));
      expect(logText()).not.toContain("Draft words");
      expect(logText()).toContain("Sources");
      expect(logText()).toContain("[1] Course catalog: CSE 332");
      expect(busy()).toBeNull();
      expect(statusShown()).toEqual([]);
      expect(retry()).toBeNull();
      fireEvent.change(box(), { target: { value: "again" } });
      expect(sendBtn()).toBeEnabled();
      expect(api.posts()).toHaveLength(1);
    });

  it("AC-10 the next request's history holds the finished answer only", async () => {
    const { push, stream, user, api } = await streaming();
    await push(status("write"), delta("Partial [1]"), delta(" piece"));
    await push(done("The finished answer [1]."));
    await flush(() => stream.close());
    await send(user, "second");
    expect(api.bodies()[1]).toEqual({
      question: "second",
      major: "cs",
      history: [
        { role: "user", content: "my question" },
        { role: "assistant", content: "The finished answer [1]." },
      ],
    });
  });

  it("contract: a reply without deltas goes from status to the result", async () => {
    const { push } = await streaming();
    await push(done("You're welcome!", { status: "chat" }));
    await waitFor(() => expect(logText()).toContain("You're welcome!"));
    expect(statusShown()).toEqual([]);
    expect(busy()).toBeNull();
  });

  it("contract: raw HTML in a streamed piece is not rendered", async () => {
    const { push } = await streaming();
    await push(delta('Hi [1] <img src="x" onerror="alert(1)"> [tap](javascript:alert(1))'));
    expect(logText()).toContain("Hi [1]");
    expect(document.body.querySelector("img, script, [onerror]")).toBeNull();
    expect(log().querySelector("a[href]")).toBeNull();
  });
});

describe("AC-20 text arrives intact", () => {
  const PIECES = ['He said "go" [1].', "\n\nCaf\u00e9 \u4e2d \\ ", "\u{1F393}\u{1F468}\u200d",
    "\u{1F4BB}", " [see below]", " and [1"];
  const WHOLE = PIECES.join("");
  const LINES = [status("write"), ...PIECES.map(delta)];
  const bytes = (lines: unknown[]) =>
    new TextEncoder().encode(lines.map((l) => JSON.stringify(l) + "\n").join(""));

  function expectIntact() {
    expect(logText()).toContain('He said "go" [1].');
    expect(logText()).toContain("Caf\u00e9 \u4e2d \\ \u{1F393}\u{1F468}\u200d\u{1F4BB}");
    expect(logText()).toContain("[see below] and [1");
    expect(logText()).not.toContain("\ufffd");
    expect(log().querySelectorAll("p").length).toBeGreaterThanOrEqual(2);
  }

  it.each([1, 3, 7, 100000])(
    "AC-20 lines and characters split into chunks of %i bytes",
    async (size) => {
      const { stream, user, api } = await streaming();
      const write = (all: Uint8Array) => {
        for (let i = 0; i < all.length; i += size) stream.bytes(all.slice(i, i + size));
      };
      await flush(() => write(bytes(LINES)));
      await waitFor(() => expectIntact());
      expect(retry()).toBeNull();
      await flush(() => {
        write(bytes([done(WHOLE)]));
        stream.close();
      });
      await waitFor(() => expect(busy()).toBeNull());
      expectIntact();
      await send(user, "next");
      expect(api.bodies()[1].history[1].content).toBe(WHOLE);
    },
    20000,
  );

  it("AC-20 a chunk boundary inside an emoji, read in separate turns", async () => {
    const { stream } = await streaming();
    const all = bytes([delta("ok [1] \u{1F393} end")]);
    const cut = all.indexOf(0xf0) + 2; // inside the four bytes of the emoji
    expect(cut).toBeGreaterThan(2);
    await flush(() => stream.bytes(all.slice(0, cut)));
    expect(logText()).not.toContain("ok [1]"); // the line isn't finished
    await flush(() => stream.bytes(all.slice(cut)));
    await waitFor(() => expect(logText()).toContain("ok [1] \u{1F393} end"));
  });
});

describe("AC-15 failures", () => {
  type Stream = ReturnType<typeof liveStream>;
  const errorLine = (error: string) => (s: Stream) => {
    s.line({ type: "error", error, message: "server detail" });
    s.close();
  };
  const FAILURES: [string, (s: Stream) => void, string][] = [
    ["an llm_error line", errorLine("llm_error"), GENERIC_MSG],
    ["an llm_not_configured line", errorLine("llm_not_configured"), SETUP_MSG],
    ["a knowledge base line", errorLine("knowledge_base_unavailable"), GENERIC_MSG],
    ["an internal_error line", errorLine("internal_error"), GENERIC_MSG],
    ["a broken connection", (s) => s.fail(), GENERIC_MSG],
    ["a malformed line", (s) => s.text("{not json\n"), GENERIC_MSG],
    ["a line that is not an object", (s) => s.text("null\n"), GENERIC_MSG],
    ["a done line with a bad result", (s) => {
      s.line({ type: "done", result: { answer: 42 } });
      s.close();
    }, GENERIC_MSG],
    ["an end without done or error", (s) => s.close(), GENERIC_MSG],
    ["an end in the middle of a line", (s) => {
      s.text('{"type":"done","res');
      s.close();
    }, GENERIC_MSG],
  ];
  const WHEN: [string, unknown[]][] = [
    ["before any line", []],
    ["after a status", [status("lookup")]],
    ["after deltas", [status("write"), delta("Half an [1] answer"), delta(" more")]],
  ];

  describe.each(WHEN)("%s", (_when, before) => {
    it.each(FAILURES)("AC-15 %s: message, no partial text, Try again succeeds", async (
      _name, fail, message,
    ) => {
      const { push, stream, api, user } = await streaming();
      await push(...before);
      await flush(() => fail(stream));
      await waitFor(() => expect(norm(chat())).toContain(message));
      expect(logText()).not.toContain("Half an");
      expect(logText()).toContain("my question");
      expect(norm(chat())).not.toContain("server detail");
      expect(statusShown()).toEqual([]);
      expect(busy()).toBeNull();
      expect(retry()).toBeEnabled();
      fireEvent.change(box(), { target: { value: "draft" } });
      expect(sendBtn()).toBeEnabled();

      await user.click(retry()!);
      await waitFor(() => expect(logText()).toContain("next reply"));
      expect(api.posts()).toHaveLength(2);
      expect(String(api.posts()[1][0])).toBe(`${BASE}/ask/stream`);
      expect(api.posts()[1][1].body).toBe(api.posts()[0][1].body);
      expect(norm(chat())).not.toContain(message);
      expect(logText()).not.toContain("Half an");
    });
  });

  it("AC-15 a fetch that fails outright says the advisor can't be reached", async () => {
    const { user } = await setup({ ask: () => Promise.reject(new TypeError("down")) });
    await send(user, "q");
    await waitFor(() => expect(norm(chat())).toContain(NETWORK_MSG));
    expect(retry()).toBeEnabled();
  });

  it("AC-15 a failed partial answer never enters history", async () => {
    const { push, stream, user, api } = await streaming();
    await push(delta("Half an [1] answer"));
    await flush(() => stream.fail());
    await waitFor(() => expect(retry()).not.toBeNull());
    await send(user, "another");
    expect(api.bodies()[1]).toEqual({ question: "another", major: "cs" });
  });
});

describe("AC-22 New chat", () => {
  it.each([
    ["before any line", []],
    ["during a status", [status("plan")]],
    ["while text grows", [delta("Old [1] text")]],
  ] as [string, unknown[]][])("AC-22 aborts the request %s", async (_n, before) => {
    const { push, stream, user, api } = await streaming();
    await push(...before);
    expect(stream.signal()).toBeDefined();
    expect(stream.signal()!.aborted).toBe(false);
    await user.click(newChat());
    await flush();
    expect(stream.signal()!.aborted).toBe(true);
    expect(logText()).toBe("");
    expect(statusShown()).toEqual([]);
    expect(retry()).toBeNull();
    expect(norm(chat())).not.toContain(GENERIC_MSG);
    expect(norm(chat())).not.toContain(NETWORK_MSG);
    await send(user, "fresh");
    expect(api.bodies()[1]).toEqual({ question: "fresh", major: "cs" });
    await waitFor(() => expect(logText()).toContain("next reply"));
  });

  it("AC-22 late events change nothing, even from a stream that ignores the abort", async () => {
    const { push, stream, user, api } = await streaming({ honorAbort: false });
    await push(delta("Old [1] text"));
    await user.click(newChat());
    await send(user, "fresh");
    await waitFor(() => expect(logText()).toContain("next reply"));
    const before = norm(chat());
    await push(status("search"), delta("LATE"), done("LATE ANSWER [1]", { citations: [CITE] }));
    expect(norm(chat())).toBe(before);
    await push({ type: "error", error: "llm_error", message: "x" });
    await flush(() => stream.close());
    expect(norm(chat())).toBe(before);
    expect(retry()).toBeNull();
    await send(user, "third");
    expect(api.bodies()[2].history.map((m: any) => m.content)).toEqual(["fresh", "next reply"]);
  });
});

/** Each send gets its own live stream; `push` writes to the newest. */
async function conversation() {
  const streams: ReturnType<typeof liveStream>[] = [];
  const ctx = await setup({
    ask: (_b, _i, init) => {
      const s = liveStream();
      streams.push(s);
      return s.respond(init);
    },
  });
  const current = () => streams[streams.length - 1];
  const push = (...lines: unknown[]) => flush(() => lines.forEach((l) => current().line(l)));
  return { ...ctx, current, push };
}

/** The list item of the latest student message with exactly this text. */
function studentItem(question: string): HTMLLIElement {
  const found = within(log()).getAllByText(question);
  const li = found[found.length - 1].closest("li");
  expect(li).not.toBeNull();
  return li!;
}

/**
 * jsdom has no layout. This sets the window height, gives chosen list items (and whatever is
 * inside them) a height, gives every other element `others`, and records scrollIntoView.
 */
async function withLayout(
  innerHeight: number,
  run: (ctx: {
    heights: Map<Element, number>;
    others: (h: number) => void;
    scrolls: { el: Element; args: unknown[] }[];
    /** Wait out a scroll deferred to a later frame. */
    later: () => Promise<void>;
  }) => Promise<void>,
) {
  const original = Object.getOwnPropertyDescriptor(window, "innerHeight")!;
  Object.defineProperty(window, "innerHeight", { configurable: true, value: innerHeight });
  const heights = new Map<Element, number>();
  let rest = 0;
  const scrolls: { el: Element; args: unknown[] }[] = [];
  try {
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (
      this: Element,
    ) {
      const li = this.closest("li");
      const height = (li && heights.get(li)) ?? rest;
      return {
        x: 0, y: 0, top: 0, left: 0, right: 300, bottom: height, width: 300, height,
        toJSON: () => ({}),
      } as DOMRect;
    });
    vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (
      this: Element,
      ...args: any[]
    ) {
      scrolls.push({ el: this, args });
    });
    const later = () =>
      act(async () => {
        await new Promise((r) => setTimeout(r, 50));
      });
    await run({ heights, others: (h) => (rest = h), scrolls, later });
  } finally {
    Object.defineProperty(window, "innerHeight", original);
  }
}

/** The one "start" scroll: on the question's item, or on the reply's item when `tall`. */
function expectStartScroll(
  scrolls: { el: Element; args: unknown[] }[],
  question: Element,
  answer: string,
  tall: boolean,
) {
  expect(scrolls.map((c) => c.args)).toEqual([[{ block: "start" }]]);
  const el = scrolls[0].el;
  const reply = document.querySelector("li[data-fill]")!;
  expect(reply).not.toBeNull();
  expect(norm(reply)).toContain(answer);
  expect(question.compareDocumentPosition(reply) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  if (tall) {
    expect(el).toBe(reply);
  } else {
    expect(el.closest("li")).toBe(question);
    expect(norm(el)).toBe(norm(question));
  }
}

describe("AC-23 which message the start scroll is on", () => {
  /** [window height, question height, is it taller than a third] */
  const SIZES: [number, number, boolean][] = [
    [900, 0, false],
    [900, 299, false],
    [900, 300, false],
    [900, 301, true],
    [600, 200, false],
    [600, 201, true],
    [1000, 333, false],
    [1000, 334, true],
    [900, 2000, true],
  ];

  it.each(SIZES)(
    "AC-23 window %i, question height %i (taller than a third: %s)",
    async (windowHeight, height, tall) => {
      await withLayout(windowHeight, async ({ heights, others, scrolls, later }) => {
        const { push, user } = await conversation();
        await send(user, "question one");
        await push(status("lookup"), status("write"));
        const question = studentItem("question one");
        heights.set(question, height);
        others(tall ? 0 : 5000); // measuring anything but the question gives the wrong answer
        scrolls.length = 0;
        await push(delta("First [1]"));
        await later();
        expectStartScroll(scrolls, question, "First [1]", tall);

        scrolls.length = 0;
        await push(delta(" second\n\nthird"));
        await push(done("First [1] second third", { citations: [CITE] }));
        await later();
        expect(scrolls).toEqual([]);
      });
    },
  );

  it.each([
    ["short after a tall one", 800, 100, false],
    ["tall after a short one", 100, 800, true],
  ])(
    "AC-23 a follow-up is judged and scrolled by the latest question: %s",
    async (_n, firstHeight, secondHeight, tall) => {
      await withLayout(900, async ({ heights, scrolls, later }) => {
        const { push, current, user } = await conversation();
        await send(user, "question one");
        heights.set(studentItem("question one"), firstHeight);
        await push(delta("Reply one [1]"));
        await push(done("Reply one [1]"));
        await flush(() => current().close());
        await send(user, "question two");
        const question = studentItem("question two");
        heights.set(question, secondHeight);
        await later();
        scrolls.length = 0;
        await push(delta("Reply two [1]"));
        await later();
        expectStartScroll(scrolls, question, "Reply two [1]", tall);
      });
    },
  );

  it("AC-23 the same words asked twice: the scroll is on the second copy", async () => {
    await withLayout(900, async ({ scrolls, later }) => {
      const { push, current, user } = await conversation();
      await send(user, "again please");
      const first = studentItem("again please");
      await push(delta("Reply one [1]"));
      await push(done("Reply one [1]"));
      await flush(() => current().close());
      await send(user, "again please");
      const second = studentItem("again please");
      expect(second).not.toBe(first);
      await later();
      scrolls.length = 0;
      await push(delta("Reply two [1]"));
      await later();
      expectStartScroll(scrolls, second, "Reply two [1]", false);
    });
  });

  it.each([
    ["before any delta", [status("lookup")], 100, false],
    ["after deltas", [delta("Half [1]")], 100, false],
    ["after deltas, tall question", [delta("Half [1]")], 800, true],
  ] as [string, unknown[], number, boolean][])(
    "AC-23 Try again after a failure %s scrolls for the question being retried",
    async (_n, before, height, tall) => {
      await withLayout(900, async ({ heights, others, scrolls, later }) => {
        const { push, current, user } = await conversation();
        await send(user, "question one");
        await push(delta("Reply one [1]"));
        await push(done("Reply one [1]"));
        await flush(() => current().close());
        await send(user, "question two");
        await push(...before);
        await flush(() => current().fail());
        await waitFor(() => expect(retry()).not.toBeNull());
        await user.click(retry()!);
        await flush();
        const question = studentItem("question two");
        heights.set(question, height);
        others(tall ? 0 : 5000);
        await later();
        scrolls.length = 0;
        await push(delta("Retried [1]"));
        await later();
        expectStartScroll(scrolls, question, "Retried [1]", tall);
      });
    },
  );
});

describe("AC-23 scrolling", () => {
  type Call = { kind: "to" | "into"; args: unknown[]; el?: Element };

  async function recording(
    run: (ctx: Awaited<ReturnType<typeof streaming>> & {
      calls: Call[];
      intos: () => Call[];
      move: (y: number) => void;
      open: (name: "Chat" | "Plan") => Promise<Call[]>;
    }) => Promise<void>,
  ) {
    const original = Object.getOwnPropertyDescriptor(window, "scrollY")!;
    let y = 0;
    Object.defineProperty(window, "scrollY", { configurable: true, get: () => y });
    try {
      const ctx = await streaming();
      const calls: Call[] = [];
      vi.spyOn(window, "scrollTo").mockImplementation(((...args: any[]) => {
        calls.push({ kind: "to", args });
        y = args[1];
      }) as any);
      vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (
        this: Element,
        ...args: any[]
      ) {
        calls.push({ kind: "into", args, el: this });
      });
      const later = () =>
        act(async () => {
          await new Promise((r) => setTimeout(r, 50));
        });
      const push = async (...lines: unknown[]) => {
        await ctx.push(...lines);
        await later(); // allow a scroll deferred to the next frame
      };
      const open = async (name: "Chat" | "Plan") => {
        calls.length = 0;
        await ctx.user.click(tab(name));
        await later();
        return [...calls];
      };
      await run({
        ...ctx, push, calls, open,
        intos: () => calls.filter((c) => c.kind === "into"),
        move: (to) => (y = to),
      });
    } finally {
      Object.defineProperty(window, "scrollY", original);
    }
  }

  it("AC-23 one start scroll at the first delta, none while text grows or at done", async () => {
    await recording(async ({ push, calls, intos }) => {
      await push(status("lookup"), status("write"));
      calls.length = 0;
      await push(delta("First [1]"));
      expect(intos()).toHaveLength(1);
      expect(intos()[0].args).toEqual([{ block: "start" }]);
      expect(intos()[0].el!.closest("li")).toBe(studentItem("my question"));
      expect(norm(intos()[0].el)).toContain("my question");
      expect(norm(intos()[0].el)).not.toContain("First [1]");
      calls.length = 0;
      await push(delta(" second"));
      await push(delta("\n\nthird\n\n- four"));
      await push(done("First [1] second third four", { citations: [CITE] }));
      expect(logText()).toContain("Sources");
      expect(calls).toEqual([]);
    });
  });

  /** After a return from Plan: the position first, then one "nearest" scroll. */
  function restoredThenShown(list: Call[]) {
    expect(list.map((c) => c.kind)).toEqual(["to", "into"]);
    expect(list[0].args).toEqual([0, 500]);
    expect(list[1].args).toEqual([{ block: "nearest" }]);
    return list[1].el!;
  }

  it("AC-23 first delta on Plan: returning mid-stream shows it once, then nothing", async () => {
    await recording(async ({ push, calls, open, move }) => {
      move(500);
      await open("Plan");
      move(900);
      await push(delta("Arrived [1]"));
      expect(norm(restoredThenShown(await open("Chat")))).toContain("Arrived [1]");
      calls.length = 0;
      await push(delta(" and more"));
      await push(done("Arrived [1] and more"));
      expect(calls).toEqual([]);
      move(640);
      expect((await open("Plan")).map((c) => c.args)).toEqual([[0, 0]]);
      expect((await open("Chat")).map((c) => c.args)).toEqual([[0, 640]]);
    });
  });

  it("AC-23 first delta and done on Plan: one scroll on return", async () => {
    await recording(async ({ push, open, move }) => {
      move(500);
      await open("Plan");
      await push(delta("Arrived [1]"), delta(" fully"));
      await push(done("Arrived [1] fully"));
      expect(norm(restoredThenShown(await open("Chat")))).toContain("Arrived [1] fully");
    });
  });

  // Spec ambiguity: the first delta was seen on Chat and only `done` arrives on Plan. Both
  // readings are accepted: no scroll on return, or one "nearest" scroll as for a reply.
  it("AC-23 done on Plan after a delta seen on Chat: restores, never a start scroll", async () => {
    await recording(async ({ push, open, move }) => {
      await push(delta("Seen [1]"));
      move(500);
      await open("Plan");
      await push(done("Seen [1]"));
      const list = await open("Chat");
      expect(list[0]).toEqual({ kind: "to", args: [0, 500] });
      expect(list.length).toBeLessThanOrEqual(2);
      for (const c of list.slice(1)) expect(c.args).toEqual([{ block: "nearest" }]);
    });
  });

  it("AC-23 a failure after deltas while on Plan scrolls the error box on return", async () => {
    await recording(async ({ push, stream, open, move }) => {
      await push(delta("Half [1]"));
      move(500);
      await open("Plan");
      await flush(() => stream.fail());
      const el = restoredThenShown(await open("Chat"));
      expect(el.contains(retry())).toBe(true);
      expect(norm(el)).toContain(GENERIC_MSG);
    });
  });

  it("AC-23 a reply without deltas still scrolls into view", async () => {
    await recording(async ({ push, calls, intos }) => {
      calls.length = 0;
      await push(done("A direct reply", { status: "chat" }));
      await waitFor(() => expect(intos().length).toBeGreaterThan(0));
      expect(norm(intos()[intos().length - 1].el)).toContain("A direct reply");
    });
  });
});

/** An "old" question, then New chat, then a "fresh" one that is still waiting. */
async function replaced(oldLines: unknown[] = [], freshLines: unknown[] = []) {
  const old = liveStream({ honorAbort: false });
  const next = liveStream();
  const ctx = await setup({
    ask: (_b, i, init) =>
      i === 0 ? old.respond(init) : i === 1 ? next.respond(init) : okStream(chatReply("third reply")),
  });
  const pushTo = (s: ReturnType<typeof liveStream>) => (...lines: unknown[]) =>
    flush(() => lines.forEach((l) => s.line(l)));
  await send(ctx.user, "old");
  await pushTo(old)(...oldLines);
  await ctx.user.click(newChat());
  await send(ctx.user, "fresh");
  await pushTo(next)(...freshLines);
  fireEvent.change(box(), { target: { value: "draft" } });
  return { ...ctx, old, next, late: pushTo(old), push: pushTo(next) };
}

describe("AC-22 late events while the new reply is still waiting", () => {
  type Stream = ReturnType<typeof liveStream>;
  const LATE: [string, (s: Stream) => void][] = [
    ["a status", (s) => s.line(status("search"))],
    ["a delta", (s) => s.line(delta("LATE [1]"))],
    ["a done", (s) => s.line(done("LATE ANSWER [1]", { citations: [CITE] }))],
    ["an error line", (s) => s.line({ type: "error", error: "llm_error", message: "x" })],
    ["an end of stream", (s) => s.close()],
    ["a broken connection", (s) => s.fail()],
  ];
  const STATES: [string, unknown[], unknown[], string[]][] = [
    ["no line yet", [], [], [THINKING]],
    ["a status shown", [status("lookup")], [status("plan")], ["Building your plan\u2026"]],
    ["its text growing", [delta("Old [1] text")], [delta("New [1] text")], []],
  ];

  describe.each(STATES)("new reply has %s", (_state, oldLines, freshLines, shown) => {
    it.each(LATE)("AC-22 %s from the old request changes nothing", async (_n, late) => {
      const { old, push, api, user } = await replaced(oldLines, freshLines);
      const before = norm(chat());
      const html = () => (logText() ? log().innerHTML : "");
      const beforeHtml = html();

      await flush(() => late(old));

      expect(norm(chat())).toBe(before);
      expect(html()).toBe(beforeHtml);
      expect(statusShown()).toEqual(shown);
      expect(retry()).toBeNull();
      expect(sendBtn()).toBeDisabled();
      await user.click(sendBtn());
      expect(api.posts()).toHaveLength(2);

      // the new reply still finishes as usual
      await push(done("Fresh answer [1]."));
      await waitFor(() => expect(logText()).toContain("Fresh answer [1]."));
      expect(logText()).not.toContain("LATE");
      expect(logText()).not.toContain("Old");
      expect(sendBtn()).toBeEnabled();
    });
  });

  it("AC-22 a whole late reply leaves the wait, and history, untouched", async () => {
    const { old, late, push, api, user } = await replaced();
    await late(status("search"), delta("LATE [1]"), done("LATE ANSWER [1]"));
    await flush(() => old.close());
    expect(statusShown()).toEqual([THINKING]);
    expect(logText()).not.toContain("LATE");
    expect(sendBtn()).toBeDisabled();
    await push(done("Fresh answer"));
    await send(user, "third");
    expect(api.bodies()[2].history.map((m: any) => m.content)).toEqual(["fresh", "Fresh answer"]);
  });

  it("AC-22 a response that only arrives after New chat changes nothing", async () => {
    const first = deferred<Response>();
    const next = liveStream();
    const { user } = await setup({
      ask: (_b, i, init) => (i === 0 ? first.promise : next.respond(init)),
    });
    await send(user, "old");
    await user.click(newChat());
    await send(user, "fresh");
    fireEvent.change(box(), { target: { value: "draft" } });
    const before = norm(chat());
    await flush(() =>
      first.resolve(ndjson(status("search"), delta("LATE [1]"), done("LATE ANSWER [1]"))),
    );
    expect(norm(chat())).toBe(before);
    expect(statusShown()).toEqual([THINKING]);
    expect(sendBtn()).toBeDisabled();
  });
});

describe("AC-29 room to stream (data-fill)", () => {
  const filled = () => [...document.querySelectorAll("[data-fill]")];
  /** Exactly one item has data-fill: a list item holding this text. */
  function expectFilled(text: string) {
    const items = filled();
    expect(items).toHaveLength(1);
    expect(items[0].tagName).toBe("LI");
    expect(log().contains(items[0])).toBe(true);
    expect(norm(items[0])).toContain(text);
    expect(norm(items[0])).not.toContain("question");
  }

  it("AC-29 appears with the first delta, not before", async () => {
    const { push, current, user } = await conversation();
    await send(user, "question one");
    expect(filled()).toEqual([]);
    for (const [stage] of STAGES) {
      await push(status(stage));
      expect(filled()).toEqual([]);
    }
    await flush(() => current().text('{"type":"delta","text":"First [1]"')); // line not ended
    expect(filled()).toEqual([]);
    await flush(() => current().text("}\n"));
    expectFilled("First [1]");
    await push(delta(" second"));
    expectFilled("First [1] second");
  });

  it.each([
    ["the question", 100, false],
    ["the reply, for a tall question", 800, true],
  ])("AC-29 is there at the moment scrollIntoView is called on %s", async (_n, height, tall) => {
    await withLayout(900, async ({ heights }) => {
      const { push, user } = await conversation();
      await send(user, "question one");
      heights.set(studentItem("question one"), height);
      const seen: { block: unknown; onFilled: boolean; count: number; text: string }[] = [];
      vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (
        this: Element,
        arg?: any,
      ) {
        seen.push({
          block: arg?.block,
          onFilled: this.closest("li[data-fill]") !== null,
          count: filled().length,
          text: norm(filled()[0]),
        });
      });
      await push(delta("First [1]"));
      await flush();
      const start = seen.filter((c) => c.block === "start");
      expect(start).toHaveLength(1);
      expect(start[0]).toMatchObject({ onFilled: tall, count: 1 });
      expect(start[0].text).toContain("First [1]");
    });
  });

  it("AC-29 stays after done, until the next message is sent; never more than one", async () => {
    const { push, current, user, api } = await conversation();
    await send(user, "question one");
    await push(delta("Draft one [1]"));
    await push(done("Final one [1].", { citations: [CITE] }));
    await flush(() => current().close());
    await waitFor(() => expect(logText()).toContain("Sources"));
    expectFilled("Final one [1].");

    fireEvent.change(box(), { target: { value: "typing, not sent yet" } });
    expectFilled("Final one [1].");
    await user.click(tab("Plan"));
    await user.click(tab("Chat"));
    expectFilled("Final one [1].");

    await send(user, "question two");
    expect(api.posts()).toHaveLength(2);
    expect(filled()).toEqual([]); // gone while the next reply is still waiting
    await push(status("write"));
    expect(filled()).toEqual([]);
    await push(delta("Second [1]"));
    expectFilled("Second [1]");
    await push(done("Second [1] done"));
    expectFilled("Second [1] done");
  });

  it("AC-29 is gone after New chat, and late events don't bring it back", async () => {
    const { push, late, user } = await replaced([delta("Old [1] text")]);
    expect(filled()).toEqual([]);
    await late(delta(" LATE"), done("LATE ANSWER [1]"));
    expect(filled()).toEqual([]);
    await push(delta("New [1]"));
    expectFilled("New [1]");
    await push(done("New [1] done"));
    await user.click(newChat());
    expect(filled()).toEqual([]);
    await send(user, "question after");
    expect(filled()).toEqual([]);
    await waitFor(() => expect(logText()).toContain("third reply"));
    expect(filled()).toEqual([]);
  });

  it.each([
    ["an error line", (s: ReturnType<typeof liveStream>) =>
      s.line({ type: "error", error: "llm_error", message: "x" })],
    ["a broken connection", (s: ReturnType<typeof liveStream>) => s.fail()],
    ["a malformed line", (s: ReturnType<typeof liveStream>) => s.text("{not json\n")],
    ["an end without done", (s: ReturnType<typeof liveStream>) => s.close()],
  ])("AC-29 is gone after a failure: %s; Try again gets it anew", async (_n, fail) => {
    const { push, current, user } = await conversation();
    await send(user, "question one");
    await push(delta("Half [1]"));
    expectFilled("Half [1]");
    await flush(() => fail(current()));
    await waitFor(() => expect(retry()).not.toBeNull());
    expect(filled()).toEqual([]);
    await user.click(retry()!);
    await flush();
    expect(filled()).toEqual([]);
    await push(delta("Again [1]"));
    expectFilled("Again [1]");
  });

  it.each(["chat", "refused", "answered"])(
    "AC-29 a %s reply without deltas never has it",
    async (kind) => {
      const { push, current, user } = await conversation();
      await send(user, "question one");
      await push(delta("Streamed [1]"));
      await push(done("Streamed [1]"));
      await flush(() => current().close());
      await send(user, "question two");
      await push(status("write"));
      expect(filled()).toEqual([]);
      await push(done("A whole reply", { status: kind, refused: kind === "refused" }));
      await flush(() => current().close());
      await waitFor(() => expect(logText()).toContain("A whole reply"));
      expect(filled()).toEqual([]);
    },
  );

  it("AC-29 a failure with no deltas never has it", async () => {
    const { push, user } = await conversation();
    await send(user, "question one");
    await push({ type: "error", error: "llm_error", message: "x" });
    await waitFor(() => expect(retry()).not.toBeNull());
    expect(filled()).toEqual([]);
  });
});
