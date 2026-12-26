/**
 * specs/chat-page.md, website. AC ids in test names are from that spec.
 * The site now posts to /ask/stream (specs/orchestrator.md), so replies are NDJSON streams;
 * what is specific to streaming is in stream.test.tsx.
 */
import { act, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../src/App";
import { BASE, PLAN_A, feasible } from "./fixtures";
import {
  chatReply, deferred, errorStream, fireEvent, jsonResponse, mockApi, norm, okJson, okStream,
  screen, setNum, settle, ui, waitFor, within, type ApiOpts, type User,
} from "./helpers";

const DISCLAIMER =
  "I can make mistakes. Check important decisions with an adviser. Don't share private details like your student number.";
const EXAMPLES = [
  "I'm new to programming. Make me a plan from autumn 2026 to spring 2030.",
  "What do I need to take before CSE 332?",
  "How do I apply to the CS major?",
];
const NETWORK_MSG = "Can't reach the advisor. Is the API running?";
const SETUP_MSG = "The advisor isn't set up yet. Add an API key on the server.";
const GENERIC_MSG = "Something went wrong. Please try again.";
const TOO_LONG = "Messages can be up to 1000 characters.";
const ADVISER = "Best for a human adviser";
const THINKING = "Thinking\u2026";
const LINK_NAME = "Contact Allen School advising";
const LINK_URL = "https://www.cs.washington.edu/academics/undergraduate/advising/";
const OFF_TOPIC_MSG =
  "I can only help with UW CS advising. Try asking about courses, degree plans or applying to the major.";

async function setupChat(opts: ApiOpts = {}) {
  const api = mockApi(opts);
  const user = userEvent.setup();
  const view = render(<App />);
  await waitFor(() => {
    if (!api.isCoursesSettled()) throw new Error("courses not requested/settled yet");
  });
  await settle();
  return { api, user, view };
}

const chat = () => screen.getByRole("region", { name: "Chat" });
const box = () =>
  within(chat()).getByRole("textbox", { name: "Message" }) as HTMLTextAreaElement;
const sendBtn = () => within(chat()).getByRole("button", { name: "Send" });
const log = () => within(chat()).getByRole("log", { name: "Conversation" });
const logText = () => {
  const el = within(chat()).queryByRole("log", { name: "Conversation" });
  return el ? norm(el) : "";
};
const newChat = () => within(chat()).queryByRole("button", { name: "New chat" });
const retry = () => within(chat()).queryByRole("button", { name: "Try again" });
const thinking = () =>
  within(chat()).queryAllByRole("status").filter((s) => norm(s).includes(THINKING));
const example = (name: string) => within(chat()).queryByRole("button", { name });
const tab = (name: "Chat" | "Plan") =>
  within(screen.getByRole("navigation")).getByRole("button", { name });
const count = (hay: string, needle: string) => hay.split(needle).length - 1;

const setText = (value: string) => fireEvent.change(box(), { target: { value } });
const enter = (extra: Record<string, unknown> = {}) =>
  fireEvent.keyDown(box(), { key: "Enter", code: "Enter", ...extra });

async function send(user: User, text: string) {
  setText(text);
  await user.click(sendBtn());
}
/** Send and wait for the reply to be on screen. */
async function exchange(user: User, question: string, shown: string) {
  await send(user, question);
  await waitFor(() => expect(logText()).toContain(shown));
  await settle();
}

const answers = (...list: string[]) => (_b: unknown, i: number) =>
  okStream(chatReply(list[i] ?? `reply ${i}`));

async function showAnswer(answer: string, extra: Record<string, unknown> = {}) {
  const ctx = await setupChat({ ask: () => okStream(chatReply(answer, extra)) });
  await send(ctx.user, "question here");
  await waitFor(() => expect(ctx.api.posts()).toHaveLength(1));
  await settle();
  await waitFor(() => expect(thinking()).toHaveLength(0));
  return ctx;
}

function failing() {
  let reject!: (e: unknown) => void;
  const promise = new Promise<Response>((_, r) => (reject = r));
  return { promise, reject };
}

describe("contract: tabs and layout", () => {
  it("heading is UW Advisor and the nav has Chat then Plan only", async () => {
    await setupChat();
    expect(screen.getByRole("heading", { level: 1, name: "UW Advisor" })).toBeInTheDocument();
    const buttons = within(screen.getByRole("navigation")).getAllByRole("button");
    expect(buttons.map((b) => norm(b))).toEqual(["Chat", "Plan"]);
    for (const b of buttons) expect(b).toBeEnabled();
  });

  it("AC-7 Chat is open on load and the Plan view is hidden but mounted", async () => {
    const { user } = await setupChat();
    expect(tab("Chat")).toHaveAttribute("aria-current", "page");
    expect(tab("Plan")).not.toHaveAttribute("aria-current", "page");
    expect(chat().closest("[hidden]")).toBeNull();
    expect(screen.queryByRole("form", { name: "Plan settings" })).toBeNull();
    // mounted all along: the Results region and form exist before the tab is ever opened
    const formsOnLoad = [...document.querySelectorAll("form")];
    await user.click(tab("Plan"));
    const form = screen.getByRole("form", { name: "Plan settings" });
    expect(formsOnLoad).toContain(form);
    await user.click(tab("Chat"));
    expect(form.isConnected).toBe(true);
    expect(form.closest("[hidden]")).not.toBeNull();
  });

  it("AC-7 switching tabs keeps the conversation, draft, plan form and plan result", async () => {
    const { user, api } = await setupChat({
      ask: answers("first reply"),
      plan: () => okJson(feasible(PLAN_A)),
    });
    await exchange(user, "first question", "first reply");
    setText("half typed");

    const region = chat();
    await user.click(tab("Plan"));
    expect(tab("Plan")).toHaveAttribute("aria-current", "page");
    expect(tab("Chat")).not.toHaveAttribute("aria-current", "page");
    expect(region.isConnected).toBe(true);
    expect(region.closest("[hidden]")).not.toBeNull();
    expect(screen.queryByRole("textbox", { name: "Message" })).toBeNull();
    setNum(ui.maxCredits(), 18);
    await user.click(ui.summer());
    await user.click(ui.build());
    await screen.findByRole("heading", { level: 2, name: "Your plan" });

    await user.click(tab("Chat"));
    expect(box()).toHaveValue("half typed");
    expect(logText()).toContain("first question");
    expect(logText()).toContain("first reply");

    await user.click(tab("Plan"));
    expect(ui.maxCredits()).toHaveValue("18"); // redesign, section 5: a slider
    expect(ui.summer()).toBeChecked();
    expect(screen.getByRole("heading", { level: 2, name: "Your plan" })).toBeInTheDocument();
    expect(api.posts()).toHaveLength(2);
  });

  it("AC-7 a reply that arrives while the Plan tab is open is kept", async () => {
    const d = deferred<Response>();
    const { user } = await setupChat({ ask: () => d.promise });
    await send(user, "slow one");
    await user.click(tab("Plan"));
    await act(async () => d.resolve(okStream(chatReply("late but kept"))));
    await settle();
    await user.click(tab("Chat"));
    await waitFor(() => expect(logText()).toContain("late but kept"));
  });
});

describe("contract: before the first message", () => {
  it("shows the disclaimer, three examples, an empty disabled input and no New chat", async () => {
    const { api } = await setupChat();
    expect(norm(chat())).toContain(DISCLAIMER);
    for (const e of EXAMPLES) expect(example(e)).toBeEnabled();
    expect(box().tagName).toBe("TEXTAREA");
    expect(box()).toHaveValue("");
    expect(sendBtn()).toBeDisabled();
    expect(newChat()).toBeNull();
    expect(thinking()).toHaveLength(0);
    expect(api.posts()).toHaveLength(0);
  });

  it.each(EXAMPLES)("AC-8 example button sends its own text: %s", async (text) => {
    const d = deferred<Response>();
    const { api, user } = await setupChat({ ask: () => d.promise });
    await user.click(example(text)!);
    expect(logText()).toContain(text);
    expect(thinking()).toHaveLength(1);
    expect(api.posts()).toHaveLength(1);
    expect(String(api.posts()[0][0])).toBe(`${BASE}/ask/stream`);
    expect(api.bodies()[0]).toEqual({ question: text, major: "cs" });
    await act(async () => d.resolve(okStream(chatReply("example answer"))));
    await waitFor(() => expect(logText()).toContain("example answer"));
    for (const e of EXAMPLES) expect(example(e)).toBeNull();
  });
});

describe("sending", () => {
  it("AC-8 Enter shows the message and Thinking, posts the question, then the answer", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupChat({ ask: () => d.promise });
    await user.type(box(), "What is CSE 311?{Enter}");
    expect(box()).toHaveValue("");
    expect(logText()).toContain("What is CSE 311?");
    expect(thinking()).toHaveLength(1);
    expect(newChat()).not.toBeNull();
    expect(api.posts()).toHaveLength(1);
    const [url, init] = api.posts()[0];
    expect(String(url)).toBe(`${BASE}/ask/stream`);
    expect(new Headers(init.headers).get("content-type")).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ question: "What is CSE 311?", major: "cs" });
    await act(async () => d.resolve(okStream(chatReply("Foundations of Computing."))));
    await waitFor(() => expect(logText()).toContain("Foundations of Computing."));
    expect(thinking()).toHaveLength(0);
    const t = logText();
    expect(t.indexOf("What is CSE 311?")).toBeLessThan(t.indexOf("Foundations of Computing."));
  });

  it("AC-8 the Send button works and clears the box", async () => {
    const { api, user } = await setupChat({ ask: answers("sent fine") });
    await exchange(user, "by button", "sent fine");
    expect(box()).toHaveValue("");
    expect(api.bodies()).toEqual([{ question: "by button", major: "cs" }]);
  });

  it("while waiting, typing works but nothing else can be sent", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupChat({
      ask: (_b, i) => (i ? okStream(chatReply("two")) : d.promise),
    });
    await send(user, "one");
    expect(box()).toBeEnabled();
    await user.type(box(), "next draft");
    expect(box()).toHaveValue("next draft");
    expect(sendBtn()).toBeDisabled();
    await user.click(sendBtn());
    enter();
    for (const e of EXAMPLES) {
      const b = example(e);
      if (b) await user.click(b);
    }
    expect(api.posts()).toHaveLength(1);
    expect(box()).toHaveValue("next draft");
    await act(async () => d.resolve(okStream(chatReply("first done"))));
    await waitFor(() => expect(logText()).toContain("first done"));
    expect(box()).toHaveValue("next draft");
    expect(sendBtn()).toBeEnabled();
  });

  it("messages are listed in order", async () => {
    const { user } = await setupChat({ ask: answers("alpha reply", "beta reply") });
    await exchange(user, "alpha question", "alpha reply");
    await exchange(user, "beta question", "beta reply");
    const t = logText();
    const at = ["alpha question", "alpha reply", "beta question", "beta reply"].map((s) =>
      t.indexOf(s),
    );
    expect(at.every((n) => n >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
  });

  it("student messages are plain text, not Markdown or HTML", async () => {
    const raw = "**bold** <b>tag</b> <img src=x onerror=alert(1)> [link](https://example.com)";
    const { user } = await setupChat({ ask: answers("fine") });
    await exchange(user, raw, "fine");
    expect(logText()).toContain(raw);
    expect(log().querySelector("strong, b, img, a")).toBeNull();
  });

  it("AC-19 double click on Send sends one request", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupChat({ ask: () => d.promise });
    setText("once");
    await user.dblClick(sendBtn());
    expect(api.posts()).toHaveLength(1);
    expect(count(logText(), "once")).toBe(1);
  });

  it("AC-19 double Enter sends one request, even with new text typed in between", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupChat({ ask: () => d.promise });
    await user.type(box(), "once{Enter}{Enter}");
    await user.type(box(), "again{Enter}{Enter}");
    expect(api.posts()).toHaveLength(1);
    expect(box().value.trim()).toBe("again");
  });

  it("AC-19 double click on an example sends one request", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupChat({ ask: () => d.promise });
    await user.dblClick(example(EXAMPLES[1])!);
    expect(api.posts()).toHaveLength(1);
  });

  it("AC-21 Shift+Enter adds a line and Enter then sends both lines", async () => {
    const { api, user } = await setupChat();
    await user.type(box(), "line one{Shift>}{Enter}{/Shift}line two");
    expect(box()).toHaveValue("line one\nline two");
    expect(api.posts()).toHaveLength(0);
    await user.type(box(), "{Enter}");
    expect(api.bodies()).toEqual([{ question: "line one\nline two", major: "cs" }]);
    await settle();
  });

  it("AC-21 Enter during IME composition does not send", async () => {
    const { api } = await setupChat();
    fireEvent.compositionStart(box());
    setText("nihon");
    enter({ isComposing: true, keyCode: 229 });
    await settle();
    expect(api.posts()).toHaveLength(0);
    expect(box()).toHaveValue("nihon");
    fireEvent.compositionEnd(box());
    enter();
    await settle();
    expect(api.bodies()).toEqual([{ question: "nihon", major: "cs" }]);
  });

  it("AC-21 Enter with keyCode 229 and isComposing false does not send", async () => {
    const { api } = await setupChat();
    setText("nihon");
    enter({ isComposing: false, keyCode: 229 });
    await settle();
    expect(api.posts()).toHaveLength(0);
    expect(box()).toHaveValue("nihon");
    enter({ isComposing: false, keyCode: 13 });
    await settle();
    expect(api.bodies()).toEqual([{ question: "nihon", major: "cs" }]);
  });
});

describe("AC-17 length limits", () => {
  it.each([["empty", ""], ["spaces", "    "], ["newlines", "\n\n \t"]])(
    "AC-17 %s cannot be sent",
    async (_n, value) => {
      const { api, user } = await setupChat();
      setText(value);
      expect(sendBtn()).toBeDisabled();
      await user.click(sendBtn());
      enter();
      await settle();
      expect(api.posts()).toHaveLength(0);
      expect(norm(chat())).not.toContain(TOO_LONG);
    },
  );

  it.each([["1", "a"], ["1000", "a".repeat(1000)]])(
    "AC-17 %s characters can be sent",
    async (_n, value) => {
      const { api, user } = await setupChat();
      setText(value);
      expect(sendBtn()).toBeEnabled();
      expect(norm(chat())).not.toContain(TOO_LONG);
      await user.click(sendBtn());
      expect(api.bodies()).toEqual([{ question: value, major: "cs" }]);
      await settle();
    },
  );

  it("AC-17 the limit is measured on trimmed text", async () => {
    const { api, user } = await setupChat();
    setText(`   ${"a".repeat(1000)} \n `);
    expect(sendBtn()).toBeEnabled();
    expect(norm(chat())).not.toContain(TOO_LONG);
    await user.click(sendBtn());
    expect(api.bodies()[0].question.trim()).toBe("a".repeat(1000));
    await settle();
  });

  it("AC-17 1001 characters cannot be sent and says why", async () => {
    const { api, user } = await setupChat();
    const value = "a".repeat(1001);
    setText(value);
    expect(sendBtn()).toBeDisabled();
    expect(norm(chat())).toContain(TOO_LONG);
    await user.click(sendBtn());
    enter();
    await settle();
    expect(api.posts()).toHaveLength(0);
    expect(box()).toHaveValue(value);
    setText("a".repeat(1000));
    expect(sendBtn()).toBeEnabled();
    expect(norm(chat())).not.toContain(TOO_LONG);
  });
});

describe("AC-17 limits count code points", () => {
  const EMOJI = "\u{1F600}";

  it("AC-17 1000 emoji can be sent", async () => {
    const { api, user } = await setupChat();
    const value = EMOJI.repeat(1000);
    setText(value);
    expect(sendBtn()).toBeEnabled();
    expect(norm(chat())).not.toContain(TOO_LONG);
    await user.click(sendBtn());
    expect(api.bodies()).toEqual([{ question: value, major: "cs" }]);
    await settle();
  });

  it("AC-17 1001 emoji cannot be sent", async () => {
    const { api, user } = await setupChat();
    setText(EMOJI.repeat(1001));
    expect(sendBtn()).toBeDisabled();
    expect(norm(chat())).toContain(TOO_LONG);
    await user.click(sendBtn());
    enter();
    await settle();
    expect(api.posts()).toHaveLength(0);
  });

  it.each([
    ["all emoji", "", 12001],
    ["emoji after one letter", "a", 12000],
  ])(
    "AC-9 a 12001 code point answer (%s) goes into history as exactly 12000",
    async (_n, prefix, emoji) => {
      const answer = prefix + EMOJI.repeat(emoji);
      const { api, user } = await setupChat({ ask: answers(answer, "done now") });
      await exchange(user, "long please", EMOJI);
      await exchange(user, "and then", "done now");
      const sent: string = api.bodies()[1].history[1].content;
      expect([...sent]).toHaveLength(12000);
      expect(sent).toBe(prefix + EMOJI.repeat(12000 - prefix.length));
      // a lone surrogate would be its own element when iterating by code point
      expect([...sent].some((c) => /^[\uD800-\uDFFF]$/.test(c))).toBe(false);
    },
  );
});

describe("AC-9 history", () => {
  it("AC-9 the second message sends the first exchange as history", async () => {
    const { api, user } = await setupChat({ ask: answers("Here it is [1].", "second reply") });
    await exchange(user, "first question", "Here it is");
    await exchange(user, "second question", "second reply");
    expect(api.bodies()).toEqual([
      { question: "first question", major: "cs" },
      {
        question: "second question",
        major: "cs",
        history: [
          { role: "user", content: "first question" },
          { role: "assistant", content: "Here it is [1]." },
        ],
      },
    ]);
    expect("history" in api.bodies()[0]).toBe(false);
  });

  it("AC-9 only the last 10 completed exchanges are sent, oldest first", async () => {
    const { api, user } = await setupChat({ ask: (_b, i) => okStream(chatReply(`answer-${i}.`)) });
    for (let i = 0; i < 13; i++) await exchange(user, `question-${i}.`, `answer-${i}.`);
    const pairs = (from: number, to: number) => {
      const out = [];
      for (let i = from; i < to; i++) {
        out.push({ role: "user", content: `question-${i}.` });
        out.push({ role: "assistant", content: `answer-${i}.` });
      }
      return out;
    };
    const bodies = api.bodies();
    expect(bodies[10].history).toEqual(pairs(0, 10));
    expect(bodies[11].history).toEqual(pairs(1, 11));
    expect(bodies[12].history).toEqual(pairs(2, 12));
    // the screen still shows the whole conversation
    expect(logText()).toContain("question-0.");
  }, 30000);

  it.each([[12000, 12000], [12001, 12000]])(
    "AC-9 an answer of %i characters goes into history as %i",
    async (length, sent) => {
      const answer = "start " + "x".repeat(length - 6);
      const { api, user } = await setupChat({ ask: answers(answer, "done now") });
      await exchange(user, "long please", "start x");
      await exchange(user, "and then", "done now");
      expect(api.bodies()[1].history[1].content).toBe(answer.slice(0, sent));
    },
  );
});

const TABLE = "| Course | Credits |\n| --- | --- |\n| CSE 311 | 4 |\n| CSE 332 | 4 |";

describe("AC-10 Markdown and sources", () => {
  it("AC-10 bold, lists and a table are real elements", async () => {
    await showAnswer(`Take **CSE 311** first.\n\n- alpha\n- beta\n\n1. one\n2. two\n\n${TABLE}`);
    const l = log();
    const texts = (root: Element, sel: string) => [...root.querySelectorAll(sel)].map((e) => norm(e));
    expect(norm(l.querySelector("strong"))).toBe("CSE 311");
    expect(texts(l, "ul li")).toEqual(expect.arrayContaining(["alpha", "beta"]));
    expect(texts(l, "ol li")).toEqual(expect.arrayContaining(["one", "two"]));
    const table = within(l).getByRole("table");
    expect(texts(table, "th")).toEqual(["Course", "Credits"]);
    expect(texts(table, "td")).toEqual(["CSE 311", "4", "CSE 332", "4"]);
  });

  it.each([
    "https://example.edu/page",
    "http://example.edu/page",
    "mailto:adviser@example.edu",
  ])("AC-10 Markdown link %s is clickable and opens in a new tab", async (url) => {
    await showAnswer(`See [the page](${url}) now.`);
    const a = within(log()).getByRole("link", { name: "the page" });
    expect(a).toHaveAttribute("href", url);
    expect(a).toHaveAttribute("target", "_blank");
    expect(a).toHaveAttribute("rel", "noopener noreferrer");
  });

  const cite = (n: number, title: string, source: string | null) => ({
    n, kind: "chunk", id: `c${n}`, title, source,
  });

  it("AC-10 sources are listed as [n] title, linked only for http(s)", async () => {
    await showAnswer("Cited answer [1] [3].", {
      citations: [
        cite(1, "Secure page", "https://example.edu/a"),
        cite(3, "Plain web page", "http://example.edu/b"),
        cite(4, "No address", null),
        cite(5, "Local file", "knowledge/notes.md"),
        cite(6, "Script address", "javascript:alert(1)"),
        cite(7, "Mail address", "mailto:x@example.edu"),
        cite(8, "Data address", "data:text/html,hi"),
      ],
    });
    expect(logText()).toContain("Sources");
    const items = within(log()).getAllByRole("listitem");
    const item = (label: string) => {
      const found = items.filter((li) => norm(li) === label);
      expect(found, label).toHaveLength(1);
      return found[0];
    };
    for (const [label, href] of [
      ["[1] Secure page", "https://example.edu/a"],
      ["[3] Plain web page", "http://example.edu/b"],
    ]) {
      const a = item(label).querySelector("a")!;
      expect(a).toHaveAttribute("href", href);
      expect(a).toHaveAttribute("target", "_blank");
      expect(a).toHaveAttribute("rel", "noopener noreferrer");
    }
    for (const label of ["[4] No address", "[5] Local file", "[6] Script address",
      "[7] Mail address", "[8] Data address"]) {
      expect(item(label).querySelector("a")).toBeNull();
    }
    const t = logText();
    expect(t.indexOf("Cited answer")).toBeLessThan(t.indexOf("Sources"));
    expect(t.indexOf("[1] Secure page")).toBeLessThan(t.indexOf("[3] Plain web page"));
  });

  it.each(["//evil.example", "http:foo"])(
    "AC-10 a citation with source %s is plain text",
    async (source) => {
      await showAnswer("Cited [1].", { citations: [cite(1, "Odd source", source)] });
      const item = within(log())
        .getAllByRole("listitem")
        .filter((li) => norm(li) === "[1] Odd source");
      expect(item).toHaveLength(1);
      expect(log().querySelector("a")).toBeNull();
    },
  );

  it("AC-10 a source title is shown as text, not as HTML", async () => {
    await showAnswer("Answer [1].", {
      citations: [cite(1, "<img src=x onerror=alert(1)>", "https://example.edu/a")],
    });
    expect(logText()).toContain("[1] <img src=x onerror=alert(1)>");
    expect(log().querySelector("img")).toBeNull();
  });

  it("AC-10 no citations means no Sources list", async () => {
    await showAnswer("Nothing cited.");
    expect(logText()).toContain("Nothing cited.");
    expect(logText()).not.toContain("Sources");
  });
});

describe("AC-16 unsafe content", () => {
  const unsafe =
    "script, img, iframe, object, embed, video, audio, svg, form, [onerror], [onclick], [onload]";
  const noUnsafe = () => {
    expect(log().querySelector(unsafe)).toBeNull();
    // the app has its own forms outside the log; none of these may exist anywhere
    expect(document.body.querySelector("script, img, iframe, object, embed, [onerror]")).toBeNull();
    for (const a of document.body.querySelectorAll("a[href]")) {
      expect(a.getAttribute("href")).toMatch(/^(https?:|mailto:)/i);
    }
  };

  it.each([
    ["script", "Before <script>window.__pwned = 1</script> after"],
    ["img onerror", 'Before <img src="x" onerror="window.__pwned=1"> after'],
    ["html link", 'Before <a href="javascript:alert(1)">tap</a> after'],
    ["iframe", 'Before\n\n<iframe src="https://example.com"></iframe>\n\nafter'],
    ["event handler", 'Before <div onclick="alert(1)">tap</div> after'],
  ])("AC-16 raw HTML (%s) is not rendered", async (_n, md) => {
    await showAnswer(md);
    expect(logText()).toContain("Before");
    noUnsafe();
    expect(log().querySelector("a")).toBeNull();
  });

  it("raw formatting tags are not rendered as HTML", async () => {
    await showAnswer("Plain <b>bolded</b> <u>under</u> text");
    expect(logText()).toContain("Plain");
    expect(log().querySelector("b, u")).toBeNull();
  });

  it.each([
    "[tap](javascript:alert(1))",
    "[tap](JavaScript:alert(1))",
    "[tap](java&#x73;cript:alert(1))",
    "[tap][r]\n\n[r]: javascript:alert(1)",
    "<javascript:alert(1)>",
    "[tap](data:text/html,hello)",
    "[tap](vbscript:msgbox)",
    "[tap](file:///etc/passwd)",
    "[tap](ftp://example.com/x)",
    "[tap](tel:5551234)",
    "[tap](irc://example.com/x)",
    "[tap](/relative/path)",
    "[tap](#anchor)",
    "[x](//evil.example)",
    "[x](http:foo)",
    "[x](https:#x)",
  ])("AC-16 non-http(s)/mailto link is not clickable: %s", async (md) => {
    await showAnswer(`Before\n\n${md}`);
    expect(logText()).toContain("Before");
    // an <a href=""> would still be clickable, so no href at all is allowed
    expect(log().querySelector("a[href]")).toBeNull();
    noUnsafe();
  });

  it.each([
    "![alt](https://example.com/pixel.png)",
    "![alt][p]\n\n[p]: https://example.com/pixel.png",
    "[![alt](https://example.com/pixel.png)](https://example.com/)",
  ])("AC-16 images are not loaded: %s", async (md) => {
    await showAnswer(`Before\n\n${md}`);
    expect(logText()).toContain("Before");
    expect(document.querySelector("img, picture, source, [src], link[rel=preload]")).toBeNull();
  });
});

describe("AC-11 reply kinds", () => {
  it("AC-11 a refusal is in a box titled for a human adviser", async () => {
    await showAnswer("I can't look at your records.", {
      status: "refused", refused: true, refusal_reason: "llm",
    });
    const l = log();
    expect(norm(l)).toContain(ADVISER);
    let el: Element | null = within(l).getByText(ADVISER);
    while (el && !norm(el).includes("I can't look at your records.")) el = el.parentElement;
    expect(el).not.toBeNull();
    expect(norm(el)).not.toContain("question here");
    expect(logText()).not.toContain("Sources");
  });

  it.each([
    ["answered", "A normal answer."],
    ["clarify", "Which quarter do you start?"],
    ["chat", "You're welcome!"],
  ])("AC-11 a %s reply shows with no adviser box", async (status, answer) => {
    await showAnswer(answer, { status });
    expect(logText()).toContain(answer);
    expect(logText()).not.toContain(ADVISER);
    expect(logText()).not.toContain("Sources");
    expect(retry()).toBeNull();
  });

  it("AC-11 refused, clarify and chat exchanges all count as history", async () => {
    const kinds = [
      chatReply("No records.", { status: "refused", refused: true, refusal_reason: "llm" }),
      chatReply("Which quarter?", { status: "clarify" }),
      chatReply("Welcome.", { status: "chat" }),
    ];
    const { api, user } = await setupChat({
      ask: (_b, i) => okStream(kinds[i] ?? chatReply("end.")),
    });
    await exchange(user, "q1", "No records.");
    await exchange(user, "q2", "Which quarter?");
    await exchange(user, "q3", "Welcome.");
    await exchange(user, "q4", "end.");
    expect(api.bodies()[3].history.map((m: any) => m.content)).toEqual([
      "q1", "No records.", "q2", "Which quarter?", "q3", "Welcome.",
    ]);
  });
});

describe("AC-15 errors", () => {
  const apiError = (status: number, error: string, message: string) => () =>
    jsonResponse(status, { error, message });
  const raw = (body: string) => () =>
    new Response(body, { status: 200, headers: { "Content-Type": "application/json" } });

  const cases: [string, () => Response | Promise<Response>, string][] = [
    ["network failure", () => Promise.reject(new TypeError("Failed to fetch")), NETWORK_MSG],
    ["llm_not_configured", () => errorStream("llm_not_configured", "server text"), SETUP_MSG],
    ["422", apiError(422, "invalid_input", "question is weird."), "question is weird."],
    ["llm_error line", () => errorStream("llm_error", "secret upstream detail"), GENERIC_MSG],
    ["knowledge base line", () => errorStream("knowledge_base_unavailable", "kb detail"),
      GENERIC_MSG],
    ["internal_error line", () => errorStream("internal_error", "Unexpected error."), GENERIC_MSG],
    ["500 text", () => new Response("Internal Server Error", { status: 500 }), GENERIC_MSG],
    ["404", () => jsonResponse(404, { detail: "Not Found" }), GENERIC_MSG],
    ["200 not JSON", raw("<html>oops</html>"), GENERIC_MSG],
    ["200 null", raw("null"), GENERIC_MSG],
    ["200 array", raw("[]"), GENERIC_MSG],
    ["200 empty object", raw("{}"), GENERIC_MSG],
    ["200 no answer", () => okStream({ ...chatReply("x"), answer: undefined }), GENERIC_MSG],
    ["200 numeric answer", () => okStream({ ...chatReply("x"), answer: 42 }), GENERIC_MSG],
    ["200 unknown status", () => okStream(chatReply("x", { status: "weird" })), GENERIC_MSG],
    ["200 citations not a list", () => okStream(chatReply("x", { citations: "none" })), GENERIC_MSG],
  ];

  it.each(cases)(
    "AC-15 %s shows its message, keeps the question and offers Try again",
    async (_n, ask, msg) => {
      const { api, user } = await setupChat({ ask });
      await send(user, "my question");
      await waitFor(() => expect(norm(chat())).toContain(msg));
      expect(count(logText(), "my question")).toBe(1);
      expect(retry()).toBeEnabled();
      expect(thinking()).toHaveLength(0);
      expect(api.posts()).toHaveLength(1);
      for (const other of [NETWORK_MSG, SETUP_MSG, GENERIC_MSG]) {
        if (other !== msg) expect(norm(chat())).not.toContain(other);
      }
    },
  );

  const failSecond = (_b: unknown, i: number) =>
    i === 1
      ? errorStream("llm_error", "x")
      : okStream(chatReply(`good-${i}.`));

  it("AC-15 Try again resends the same body without repeating the message", async () => {
    const d = deferred<Response>();
    const { api, user } = await setupChat({
      ask: (b, i) => (i === 2 ? d.promise : failSecond(b, i)),
    });
    await exchange(user, "first one", "good-0.");
    await send(user, "second one");
    await waitFor(() => expect(retry()).not.toBeNull());
    await user.dblClick(retry()!);
    expect(api.posts()).toHaveLength(3);
    expect(thinking()).toHaveLength(1);
    expect(api.bodies()[2]).toEqual(api.bodies()[1]);
    expect(api.bodies()[2]).toEqual({
      question: "second one",
      major: "cs",
      history: [
        { role: "user", content: "first one" },
        { role: "assistant", content: "good-0." },
      ],
    });
    expect(count(logText(), "second one")).toBe(1);
    await act(async () => d.resolve(okStream(chatReply("recovered."))));
    await waitFor(() => expect(logText()).toContain("recovered."));
    expect(norm(chat())).not.toContain(GENERIC_MSG);
    expect(retry()).toBeNull();
    expect(count(logText(), "second one")).toBe(1);

    await exchange(user, "third one", "good-3.");
    expect(api.bodies()[3].history).toEqual([
      { role: "user", content: "first one" },
      { role: "assistant", content: "good-0." },
      { role: "user", content: "second one" },
      { role: "assistant", content: "recovered." },
    ]);
  });

  it("AC-15 Try again can fail again and still shows one message", async () => {
    const { api, user } = await setupChat({
      ask: () => Promise.reject(new TypeError("down")),
    });
    await send(user, "stubborn");
    await waitFor(() => expect(retry()).not.toBeNull());
    await user.click(retry()!);
    await waitFor(() => expect(api.posts()).toHaveLength(2));
    await settle();
    expect(api.bodies()).toEqual([{ question: "stubborn", major: "cs" }, { question: "stubborn", major: "cs" }]);
    expect(norm(chat())).toContain(NETWORK_MSG);
    expect(count(logText(), "stubborn")).toBe(1);
  });

  it("AC-15 a new message removes the error and the failed exchange is not in history", async () => {
    const { api, user } = await setupChat({ ask: failSecond });
    await exchange(user, "first one", "good-0.");
    await send(user, "doomed one");
    await waitFor(() => expect(retry()).not.toBeNull());
    await exchange(user, "third one", "good-2.");
    expect(retry()).toBeNull();
    expect(norm(chat())).not.toContain(GENERIC_MSG);
    expect(api.bodies()[2]).toEqual({
      question: "third one",
      major: "cs",
      history: [
        { role: "user", content: "first one" },
        { role: "assistant", content: "good-0." },
      ],
    });
    await exchange(user, "fourth one", "good-3.");
    expect(api.bodies()[3].history.map((m: any) => m.content)).toEqual([
      "first one", "good-0.", "third one", "good-2.",
    ]);
  });
});

describe("AC-15 failed message after a new one", () => {
  it("AC-15 the failed student message stays in the log and the error is gone", async () => {
    const { user } = await setupChat({
      ask: (_b, i) =>
        i === 0
          ? errorStream("llm_error", "x")
          : okStream(chatReply("works now.")),
    });
    await send(user, "doomed question");
    await waitFor(() => expect(retry()).not.toBeNull());
    await exchange(user, "different question", "works now.");
    expect(count(logText(), "doomed question")).toBe(1);
    expect(logText().indexOf("doomed question")).toBeLessThan(
      logText().indexOf("different question"),
    );
    expect(norm(chat())).not.toContain(GENERIC_MSG);
    expect(retry()).toBeNull();
  });
});

describe("AC-12 and AC-20 New chat", () => {
  it("AC-12 New chat clears the conversation and the next request has no history", async () => {
    const { api, user } = await setupChat({ ask: answers("old reply", "fresh reply") });
    await exchange(user, "old question", "old reply");
    await user.click(newChat()!);
    expect(logText()).not.toContain("old question");
    expect(logText()).not.toContain("old reply");
    expect(newChat()).toBeNull();
    expect(norm(chat())).toContain(DISCLAIMER);
    for (const e of EXAMPLES) expect(example(e)).toBeEnabled();
    await exchange(user, "new question", "fresh reply");
    expect(api.bodies()[1]).toEqual({ question: "new question", major: "cs" });
  });

  it("AC-12 New chat also clears an error", async () => {
    const { user } = await setupChat({ ask: () => Promise.reject(new TypeError("down")) });
    await send(user, "failed question");
    await waitFor(() => expect(retry()).not.toBeNull());
    expect(newChat()).not.toBeNull();
    await user.click(newChat()!);
    expect(retry()).toBeNull();
    expect(norm(chat())).not.toContain(NETWORK_MSG);
    expect(logText()).not.toContain("failed question");
  });

  it("AC-12 New chat empties a typed draft", async () => {
    const { user } = await setupChat({ ask: answers("old reply") });
    await exchange(user, "old question", "old reply");
    setText("unsent draft");
    await user.click(newChat()!);
    expect(box()).toHaveValue("");
    expect(sendBtn()).toBeDisabled();
  });

  it("clicking an example keeps a typed draft", async () => {
    const { api, user } = await setupChat({ ask: answers("example reply") });
    setText("my own draft");
    await user.click(example(EXAMPLES[1])!);
    expect(api.bodies()).toEqual([{ question: EXAMPLES[1], major: "cs" }]);
    expect(box()).toHaveValue("my own draft");
    await waitFor(() => expect(logText()).toContain("example reply"));
    expect(box()).toHaveValue("my own draft");
  });

  it("AC-20 a late reply is ignored and a new message can be sent right away", async () => {
    const first = deferred<Response>();
    const second = deferred<Response>();
    const { api, user } = await setupChat({
      ask: (_b, i) => [first.promise, second.promise][i] ?? okStream(chatReply("third reply")),
    });
    await send(user, "abandoned question");
    await user.click(newChat()!);
    expect(thinking()).toHaveLength(0);
    await send(user, "current question");
    expect(api.posts()).toHaveLength(2);
    expect(api.bodies()[1]).toEqual({ question: "current question", major: "cs" });

    await act(async () => first.resolve(okStream(chatReply("stale reply"))));
    await settle();
    expect(norm(chat())).not.toContain("stale reply");
    expect(logText()).not.toContain("abandoned question");
    expect(thinking()).toHaveLength(1);
    setText("too soon");
    expect(sendBtn()).toBeDisabled();

    await act(async () => second.resolve(okStream(chatReply("current reply"))));
    await waitFor(() => expect(logText()).toContain("current reply"));
    await exchange(user, "follow up", "third reply");
    expect(api.bodies()[2].history).toEqual([
      { role: "user", content: "current question" },
      { role: "assistant", content: "current reply" },
    ]);
  });

  it("AC-20 a late reply with no new message leaves the chat empty", async () => {
    const d = deferred<Response>();
    const { user } = await setupChat({ ask: () => d.promise });
    await send(user, "abandoned question");
    await user.click(newChat()!);
    await act(async () => d.resolve(okStream(chatReply("stale reply"))));
    await settle();
    expect(norm(chat())).not.toContain("stale reply");
    expect(newChat()).toBeNull();
    expect(norm(chat())).toContain(DISCLAIMER);
  });

  it("AC-20 a late failure is ignored too", async () => {
    const d = failing();
    const { api, user } = await setupChat({
      ask: (_b, i) => (i === 0 ? d.promise : okStream(chatReply("works"))),
    });
    await send(user, "abandoned question");
    await user.click(newChat()!);
    await act(async () => d.reject(new TypeError("down")));
    await settle();
    expect(norm(chat())).not.toContain(NETWORK_MSG);
    expect(retry()).toBeNull();
    await exchange(user, "after", "works");
    expect(api.bodies()[1]).toEqual({ question: "after", major: "cs" });
  });
});

describe("AC-22 memory only", () => {
  it("AC-22 nothing is stored, no cookie, no URL change, and a reload starts empty", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const cookie = vi.spyOn(Document.prototype, "cookie", "set");
    const push = vi.spyOn(window.history, "pushState");
    const replace = vi.spyOn(window.history, "replaceState");
    const href = window.location.href;
    const { user, view } = await setupChat({
      ask: (_b, i) => (i === 1 ? jsonResponse(500, {}) : okStream(chatReply("remember me"))),
    });
    await exchange(user, "private question", "remember me");
    await send(user, "failing one");
    await waitFor(() => expect(retry()).not.toBeNull());
    // website-redesign.md, section 3: while Plan is open, and only then, the address has tab=plan.
    const written = (from: number) =>
      replace.mock.calls.slice(from).map(([, , url]) => new URL(String(url ?? href), href).href);
    for (const url of written(0)) expect(url).toBe(href);
    expect(window.location.href).toBe(href);
    let from = replace.mock.calls.length;
    await user.click(tab("Plan"));
    expect(window.location.href).toBe(`${href}&tab=plan`);
    for (const url of written(from)) expect(url).toBe(`${href}&tab=plan`);
    from = replace.mock.calls.length;
    await user.click(tab("Chat"));
    for (const url of written(from)) expect(url).toBe(href);

    expect(setItem).not.toHaveBeenCalled();
    expect(cookie).not.toHaveBeenCalled();
    expect(push).not.toHaveBeenCalled();
    // specs/major-choice.md: the major is written with replaceState; checked above.
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    expect(document.cookie).toBe("");
    expect(window.location.href).toBe(href);

    view.unmount();
    await setupChat();
    expect(logText()).not.toContain("private question");
    expect(newChat()).toBeNull();
    expect(norm(chat())).toContain(DISCLAIMER);
  });
});

describe("contract: scrolling", () => {
  it("new messages scroll into view", async () => {
    const d = deferred<Response>();
    const { user } = await setupChat({ ask: () => d.promise });
    const spy = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});
    await send(user, "scroll question");
    expect(spy).toHaveBeenCalled();
    spy.mockClear();
    await act(async () => d.resolve(okStream(chatReply("scroll reply"))));
    await waitFor(() => expect(logText()).toContain("scroll reply"));
    await waitFor(() => expect(spy).toHaveBeenCalled());
  });
});

const refusal = (answer: string, reason: string, extra: Record<string, unknown> = {}) =>
  chatReply(answer, { status: "refused", refused: true, refusal_reason: reason, ...extra });
const offTopic = () => refusal(OFF_TOPIC_MSG, "off_topic");
const adviserLinks = () => within(log()).queryAllByRole("link", { name: LINK_NAME });
/** The smallest element holding both the box title and the answer. */
function adviserBox(answer: string) {
  let el: Element | null = within(log()).getByText(ADVISER);
  while (el && !norm(el).includes(answer)) el = el.parentElement;
  expect(el).not.toBeNull();
  return el!;
}

describe("AC-27 off-topic replies and the adviser link", () => {
  it("AC-27 an off-topic refusal shows its text with no adviser box or link", async () => {
    const { user } = await setupChat({ ask: () => okStream(offTopic()) });
    await exchange(user, "what's the weather?", OFF_TOPIC_MSG);
    expect(logText()).not.toContain(ADVISER);
    expect(logText()).not.toContain(LINK_NAME);
    expect(log().querySelector("a")).toBeNull();
    expect(logText()).not.toContain("Sources");
    expect(retry()).toBeNull();
  });

  it.each(["llm", "uncited", "step_limit"])(
    "AC-27 a %s refusal shows the box ending with the adviser link",
    async (reason) => {
      const text = "I can't answer that one.";
      const { user } = await setupChat({ ask: () => okStream(refusal(text, reason)) });
      await exchange(user, "question here", text);
      expect(adviserLinks()).toHaveLength(1);
      const link = adviserLinks()[0];
      expect(link).toHaveAttribute("href", LINK_URL);
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
      const box_ = adviserBox(text);
      expect(box_.contains(link)).toBe(true);
      expect(norm(box_).endsWith(LINK_NAME)).toBe(true);
      expect(norm(box_)).not.toContain("question here");
    },
  );

  it("AC-27 the link address is fixed, not taken from the reply", async () => {
    const evil = "https://evil.example/advising";
    const text = `Go to ${evil} instead.`;
    const { user } = await setupChat({
      ask: () => okStream(refusal(text, "llm", { adviser_url: evil, link: evil })),
    });
    await exchange(user, "question here", "instead.");
    expect(adviserLinks()).toHaveLength(1);
    expect(adviserLinks()[0]).toHaveAttribute("href", LINK_URL);
  });

  it.each([
    ["answered", "A normal answer."],
    ["clarify", "Which quarter do you start?"],
    ["chat", "You're welcome!"],
  ])("AC-27 a %s reply has no adviser link", async (status, answer) => {
    await showAnswer(answer, { status });
    expect(logText()).toContain(answer);
    expect(logText()).not.toContain(LINK_NAME);
    expect(log().querySelector("a")).toBeNull();
  });

  it("AC-27 only the non-off-topic refusal in a conversation gets the box", async () => {
    const { user } = await setupChat({
      ask: (_b, i) => okStream(i === 0 ? offTopic() : refusal("No records.", "llm")),
    });
    await exchange(user, "weather?", OFF_TOPIC_MSG);
    await exchange(user, "my GPA?", "No records.");
    expect(within(log()).getAllByText(ADVISER)).toHaveLength(1);
    expect(adviserLinks()).toHaveLength(1);
    expect(norm(adviserBox("No records."))).not.toContain(OFF_TOPIC_MSG);
  });
});

describe("AC-29 off-topic history", () => {
  it("AC-29 an off-topic exchange is sent as history like any other", async () => {
    const { api, user } = await setupChat({
      ask: (_b, i) => okStream(i === 0 ? offTopic() : chatReply("next reply")),
    });
    await exchange(user, "weather?", OFF_TOPIC_MSG);
    await exchange(user, "and CSE 311?", "next reply");
    expect(api.bodies()[1]).toEqual({
      question: "and CSE 311?",
      major: "cs",
      history: [
        { role: "user", content: "weather?" },
        { role: "assistant", content: OFF_TOPIC_MSG },
      ],
    });
  });
});

describe("AC-28 tab scrolling", () => {
  /** Stub window.scrollY and window.scrollTo; `move` is the student scrolling. */
  async function scrolling(run: (ctx: {
    user: User;
    calls: () => unknown[][];
    hiddenAtCall: boolean[];
    move: (y: number) => void;
    clear: () => void;
  }) => Promise<void>) {
    const original = Object.getOwnPropertyDescriptor(window, "scrollY")!;
    let y = 0;
    Object.defineProperty(window, "scrollY", { configurable: true, get: () => y });
    try {
      const { user } = await setupChat({ ask: answers("a reply") });
      await exchange(user, "a question", "a reply");
      const region = chat();
      const hiddenAtCall: boolean[] = [];
      const spy = vi.spyOn(window, "scrollTo").mockImplementation(((...args: any[]) => {
        hiddenAtCall.push(region.closest("[hidden]") !== null);
        y = args[1];
      }) as any);
      await run({
        user,
        calls: () => spy.mock.calls as unknown[][],
        hiddenAtCall,
        move: (to) => (y = to),
        clear: () => {
          spy.mockClear();
          hiddenAtCall.length = 0;
        },
      });
    } finally {
      Object.defineProperty(window, "scrollY", original);
    }
  }

  /** Click a tab and check that every scroll it causes goes to (0, to). */
  async function open(
    user: User, name: "Chat" | "Plan", to: number,
    calls: () => unknown[][], clear: () => void,
  ) {
    clear();
    await user.click(tab(name));
    await settle();
    expect(calls().length).toBeGreaterThan(0);
    for (const c of calls()) expect(c).toEqual([0, to]);
  }

  it("AC-28 Plan opens at the top and Chat returns to where it was left", async () => {
    await scrolling(async ({ user, calls, move, clear, hiddenAtCall }) => {
      move(500);
      await open(user, "Plan", 0, calls, clear);
      move(900);
      await open(user, "Chat", 500, calls, clear);
      // a real browser can't restore the position while Chat is still hidden
      expect(hiddenAtCall[hiddenAtCall.length - 1]).toBe(false);
      expect(window.scrollY).toBe(500);
    });
  });

  it("AC-28 the position is remembered afresh on each visit, including the top", async () => {
    await scrolling(async ({ user, calls, move, clear }) => {
      for (const left of [500, 120, 0]) {
        move(left);
        await open(user, "Plan", 0, calls, clear);
        move(777);
        await open(user, "Chat", left, calls, clear);
      }
    });
  });

  it("AC-28 clicking the open tab does not scroll", async () => {
    await scrolling(async ({ user, calls, move, clear }) => {
      move(300);
      clear();
      await user.click(tab("Chat"));
      await settle();
      expect(calls()).toEqual([]);
      move(500);
      await open(user, "Plan", 0, calls, clear);
      move(900);
      clear();
      await user.click(tab("Plan"));
      await settle();
      expect(calls()).toEqual([]);
      // the second Plan click must not overwrite the remembered Chat position
      await open(user, "Chat", 500, calls, clear);
      move(640);
      clear();
      await user.click(tab("Chat"));
      await settle();
      expect(calls()).toEqual([]);
    });
  });

  it("AC-28 returning to Chat with nothing new does not scroll a message into view", async () => {
    await scrolling(async ({ user, move }) => {
      move(500);
      await user.click(tab("Plan"));
      const into = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});
      await user.click(tab("Chat"));
      await settle();
      expect(into).not.toHaveBeenCalled();
    });
  });
});

describe("AC-30 source titles", () => {
  const cite = (n: number, title: string, source: string | null = null) => ({
    n, kind: "chunk", id: `c${n}`, title, source,
  });
  const item = (label: string) => {
    const found = within(log()).getAllByRole("listitem").filter((li) => norm(li) === label);
    expect(found, label).toHaveLength(1);
    return found[0];
  };

  it.each([
    ["AU2026", "Autumn 2026"],
    ["WI2027", "Winter 2027"],
    ["SP2030", "Spring 2030"],
    ["SU2028", "Summer 2028"],
  ])("AC-30 %s in a source title shows as %s", async (code, words) => {
    await showAnswer("Cited [1].", { citations: [cite(1, `Offered in ${code}`)] });
    item(`[1] Offered in ${words}`);
    expect(logText()).not.toContain(code);
  });

  it("AC-30 both codes in a title are shown in full, linked or not", async () => {
    // the address also holds codes: only the title is rewritten
    const url = "https://example.edu/plan?from=AU2026&to=SP2030";
    await showAnswer("Cited [1] [2].", {
      citations: [
        cite(1, "Degree planner: AU2026 to SP2030", url),
        cite(2, "Degree planner: WI2027 to SU2029"),
      ],
    });
    const linked = item("[1] Degree planner: Autumn 2026 to Spring 2030");
    const a = linked.querySelector("a")!;
    expect(a).toHaveAttribute("href", url);
    expect(norm(a)).toContain("Degree planner: Autumn 2026 to Spring 2030");
    const plain = item("[2] Degree planner: Winter 2027 to Summer 2029");
    expect(plain.querySelector("a")).toBeNull();
  });

  it("AC-30 codes next to punctuation are standalone and are shown in full", async () => {
    await showAnswer("Cited [1].", { citations: [cite(1, "Plan (AU2026-SP2030), SU2027.")] });
    item("[1] Plan (Autumn 2026-Spring 2030), Summer 2027.");
  });

  it.each(["Course catalog: CSE 332", "XAU2026", "AU20265"])(
    "AC-30 the title %s is unchanged, linked or not",
    async (title) => {
      await showAnswer("Cited [1] [2].", {
        citations: [cite(1, title, "https://example.edu/a"), cite(2, title)],
      });
      expect(item(`[1] ${title}`).querySelector("a")).toHaveAttribute(
        "href", "https://example.edu/a");
      expect(item(`[2] ${title}`).querySelector("a")).toBeNull();
    },
  );

  it("AC-30 history still sends the raw answer text", async () => {
    const answer = "Your plan runs AU2026 to SP2030 [1].";
    const { api, user } = await setupChat({
      ask: (_b, i) =>
        okStream(i
          ? chatReply("second reply")
          : chatReply(answer, { citations: [cite(1, "Degree planner: AU2026 to SP2030")] })),
    });
    await exchange(user, "plan AU2026 please", "Your plan runs");
    item("[1] Degree planner: Autumn 2026 to Spring 2030");
    await exchange(user, "and then", "second reply");
    expect(api.bodies()[1].history).toEqual([
      { role: "user", content: "plan AU2026 please" },
      { role: "assistant", content: answer },
    ]);
  });
});

describe("AC-31 arrivals while the Plan tab is open", () => {
  type Scroll =
    | { kind: "to"; args: unknown[] }
    | { kind: "into"; el: Element; args: unknown[]; hidden: boolean };

  /**
   * jsdom has no layout, so both scroll functions are recorded into one ordered list.
   * window.scrollY is stubbed so the test decides where the student has scrolled to.
   */
  async function recording(
    ask: ApiOpts["ask"],
    run: (ctx: {
      user: User;
      log_: Scroll[];
      move: (y: number) => void;
      open: (name: "Chat" | "Plan") => Promise<Scroll[]>;
    }) => Promise<void>,
  ) {
    const original = Object.getOwnPropertyDescriptor(window, "scrollY")!;
    let y = 0;
    Object.defineProperty(window, "scrollY", { configurable: true, get: () => y });
    try {
      const { user } = await setupChat({ ask });
      const log_: Scroll[] = [];
      vi.spyOn(window, "scrollTo").mockImplementation(((...args: any[]) => {
        log_.push({ kind: "to", args });
        y = args[1];
      }) as any);
      vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (
        this: Element,
        ...args: any[]
      ) {
        log_.push({ kind: "into", el: this, args, hidden: this.closest("[hidden]") !== null });
      });
      const open = async (name: "Chat" | "Plan") => {
        log_.length = 0;
        await user.click(tab(name));
        await settle();
        // allow a scroll deferred to the next frame
        await act(async () => {
          await new Promise((r) => setTimeout(r, 50));
        });
        return [...log_];
      };
      await run({ user, log_, move: (to) => (y = to), open });
    } finally {
      Object.defineProperty(window, "scrollY", original);
    }
  }

  const to = (top: number) => ({ kind: "to", args: [0, top] });
  const intos = (list: Scroll[]) =>
    list.flatMap((c) => (c.kind === "into" ? [c] : []));
  const replyItem = (text: string) => {
    const li = within(log()).getByText(text).closest("li");
    expect(li).not.toBeNull();
    return li!;
  };

  /** The list is exactly: restore to 500, then one "nearest" scroll of a visible element. */
  function restoredThenShown(list: Scroll[]) {
    expect(list.map((c) => c.kind)).toEqual(["to", "into"]);
    expect(list[0]).toEqual(to(500));
    const into = intos(list)[0];
    expect(into.args).toEqual([{ block: "nearest" }]);
    expect(into.hidden).toBe(false);
    return into.el;
  }

  async function nothingNewNextTime(
    open: (name: "Chat" | "Plan") => Promise<Scroll[]>,
    move: (y: number) => void,
  ) {
    move(640);
    expect(await open("Plan")).toEqual([to(0)]);
    expect(await open("Chat")).toEqual([to(640)]);
  }

  it("AC-31 a reply that arrived on Plan: position first, then the reply, only once", async () => {
    const d = deferred<Response>();
    await recording(() => d.promise, async ({ user, move, open }) => {
      await send(user, "slow question");
      move(500);
      await open("Plan");
      move(900);
      await act(async () => d.resolve(okStream(chatReply("late reply"))));
      await settle();
      const list = await open("Chat");
      expect(restoredThenShown(list)).toBe(replyItem("late reply"));
      await nothingNewNextTime(open, move);
    });
  });

  it("AC-31 an error that arrived on Plan: position first, then the error box", async () => {
    const d = failing();
    await recording(() => d.promise, async ({ user, move, open }) => {
      await send(user, "doomed question");
      move(500);
      await open("Plan");
      move(900);
      await act(async () => d.reject(new TypeError("Failed to fetch")));
      await settle();
      const el = restoredThenShown(await open("Chat"));
      const alert = within(chat()).getByRole("alert");
      expect(norm(alert)).toContain(NETWORK_MSG);
      expect(el.contains(alert)).toBe(true);
      expect(el.contains(retry())).toBe(true);
      // the error box itself, not the whole conversation
      expect(norm(el)).not.toContain("doomed question");
      await nothingNewNextTime(open, move);
    });
  });

  it("AC-31 returning while still waiting restores only; the reply scrolls when it arrives", async () => {
    const d = deferred<Response>();
    await recording(() => d.promise, async ({ user, log_, move, open }) => {
      await send(user, "slow question");
      move(500);
      expect(await open("Plan")).toEqual([to(0)]);
      expect(await open("Chat")).toEqual([to(500)]);
      expect(thinking()).toHaveLength(1);

      log_.length = 0;
      await act(async () => d.resolve(okStream(chatReply("eventual reply"))));
      await waitFor(() => expect(logText()).toContain("eventual reply"));
      await waitFor(() => expect(intos(log_).length).toBeGreaterThan(0));
      await settle();
      expect(log_.map((c) => c.kind)).toEqual(["into"]);
      expect(intos(log_)[0].el).toBe(replyItem("eventual reply"));
      expect(intos(log_)[0].args).toEqual([{ block: "nearest" }]);
      await nothingNewNextTime(open, move);
    });
  });

  it("AC-31 a round trip with nothing pending only restores the position", async () => {
    await recording(answers("a reply"), async ({ user, move, open }) => {
      await exchange(user, "a question", "a reply");
      move(500);
      expect(await open("Plan")).toEqual([to(0)]);
      expect(await open("Chat")).toEqual([to(500)]);
    });
  });
});
