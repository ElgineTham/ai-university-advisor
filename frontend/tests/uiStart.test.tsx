/** specs/website-redesign.md, sections 1 to 4: AC-1, AC-2, AC-3, AC-22. */
import { describe, expect, it, vi } from "vitest";
import pkg from "../package.json";
import { CS_MAJOR, HCDE_MAJOR } from "./fixtures";
import {
  chatReply, deferred, fireEvent, norm, okStream, openGroup, screen, settle, ui, within,
} from "./helpers";
import {
  BASIC, MAJORS, build, button, click, fake, maybeButton, okPlan, select, setSlider, slider,
  start, tab, tick, switchMajor, itSendsAt400,
} from "./redesign";

const QUESTION = "What's your major?";
const LINE = "Plan your classes quarter by quarter, or ask a question.";
const INDEPENDENT = "An independent student project, not an official UW site.";
const BY_STEP = "Build a plan step by step";
const SEVEN = [
  "Biology", "Chemistry", "Computer Science", "Economics",
  "Human Centered Design & Engineering", "Mathematics", "Physics",
].map((title, i) => ({ ...CS_MAJOR, id: `m${i}`, short: `M${i}`, title }));

const params = () => new URLSearchParams(window.location.search);
const home = (opts = {}) => start({ search: "", toPlan: false, majors: SEVEN, ...opts });
const form = () => screen.queryByRole("form", { name: "Plan settings" });
const chat = () => screen.queryByRole("region", { name: "Chat" });
const chooseMajor = (id: string) =>
  fireEvent.change(screen.getByRole("combobox", { name: "Major" }), { target: { value: id } });

/** What the figure's kernel needs and jsdom lacks. */
function browserApis() {
  vi.stubGlobal("IntersectionObserver", class {
    constructor(private cb: (e: unknown[]) => void) {}
    observe(el: Element) {
      this.cb([{ target: el, isIntersecting: true }]);
    }
    unobserve() {}
    disconnect() {}
  });
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: false, media: query, addEventListener() {}, removeEventListener() {},
    addListener() {}, removeListener() {},
  }));
}
const figurePaths = () => Array.from(document.querySelectorAll("svg path"));

itSendsAt400();

describe("AC-1 the start page", () => {
  it("AC-1 has the heading, both lines and seven buttons in API order", async () => {
    await home();
    expect(screen.getByRole("heading", { name: QUESTION })).toBeInTheDocument();
    expect(screen.getByText(LINE)).toBeInTheDocument();
    expect(screen.getByText(INDEPENDENT)).toBeInTheDocument();
    expect(screen.getAllByRole("button").map((b) => norm(b))).toEqual(SEVEN.map((m) => m.title));
    for (const m of SEVEN) expect(button(m.title)).toHaveAccessibleName(m.title);
  });

  it("AC-1 the order is the API's, not alphabetical", async () => {
    await home({ majors: [...SEVEN].reverse() });
    expect(screen.getAllByRole("button").map((b) => norm(b))).toEqual(
      [...SEVEN].reverse().map((m) => m.title),
    );
  });

  it("AC-1 there is no chat, form, tabs or select on it", async () => {
    await home();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.queryByRole("slider")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(maybeButton(BY_STEP)).toBeNull();
  });

  it.each([3, 6])("AC-1 has a drawn figure hidden from screen readers (%i majors)", async (n) => {
    browserApis();
    await home({ majors: SEVEN.slice(0, n) });
    await settle();
    // Figure: Steps, twelve blocks
    expect(figurePaths().length).toBeGreaterThanOrEqual(12);
    expect(document.querySelectorAll("svg path.sil, svg path.hi").length).toBeGreaterThanOrEqual(12);
    for (const svg of document.querySelectorAll("svg")) {
      expect(svg.closest('[aria-hidden="true"]'), "svg inside aria-hidden").not.toBeNull();
    }
  });

  it("AC-1 the figure is not focusable and has no text of its own", async () => {
    browserApis();
    await home();
    await settle();
    const svg = figurePaths()[0]?.closest("svg");
    expect(svg).toBeTruthy();
    const hidden = svg!.closest('[aria-hidden="true"]')!;
    for (const el of [hidden, ...hidden.querySelectorAll("*")]) {
      expect(el.matches("a[href],button,input,select,textarea")).toBe(false);
      const tabindex = el.getAttribute("tabindex");
      expect(tabindex === null || Number(tabindex) < 0).toBe(true);
      expect(el.getAttribute("focusable")).not.toBe("true");
    }
    const copy = hidden.cloneNode(true) as Element;
    copy.querySelectorAll("style").forEach((s) => s.remove());
    expect(copy.textContent?.trim()).toBe("");
  });

  it("AC-1 the lines and the figure are gone once a major is chosen", async () => {
    browserApis();
    const { api } = await home();
    fireEvent.click(button("Physics"));
    await settle();
    expect(screen.queryByRole("heading", { name: QUESTION })).toBeNull();
    expect(screen.queryByText(LINE)).toBeNull();
    expect(document.querySelectorAll("svg path.sil")).toHaveLength(0);
    expect(api.posts()).toHaveLength(0);
  });

  const stillWorks = async () => {
    expect(screen.getByRole("heading", { name: QUESTION })).toBeInTheDocument();
    expect(screen.getByText(LINE)).toBeInTheDocument();
    expect(screen.getByText(INDEPENDENT)).toBeInTheDocument();
    expect(screen.getAllByRole("button").map((b) => norm(b))).toEqual(SEVEN.map((m) => m.title));
    fireEvent.click(button("Computer Science"));
    await settle();
    expect(screen.getByRole("combobox", { name: "Major" })).toHaveValue("m2");
    expect(chat()).not.toBeNull();
  };

  it("AC-1 a figure that can't start (no IntersectionObserver) doesn't break the page", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.stubGlobal("IntersectionObserver", undefined);
    vi.stubGlobal("matchMedia", undefined);
    await home();
    await settle();
    await stillWorks();
  });

  it("AC-1 a figure that throws while drawing doesn't break the page", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    browserApis();
    const real = document.createElementNS.bind(document);
    let thrown = 0;
    vi.spyOn(document, "createElementNS").mockImplementation(((ns: string, tag: string) => {
      if (tag === "path") {
        thrown++;
        throw new Error("figure broke");
      }
      return real(ns, tag);
    }) as typeof document.createElementNS);
    await home();
    await settle();
    expect(thrown, "the figure tried to draw").toBeGreaterThan(0);
    await stillWorks();
  });

  it("AC-1 a figure that throws while it is being rendered doesn't break the page", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    browserApis();
    // the DOM is the boundary: no SVG element at all can be made, so rendering the figure throws
    const real = document.createElementNS.bind(document);
    let thrown = 0;
    vi.spyOn(document, "createElementNS").mockImplementation(((ns: string, tag: string) => {
      if (ns === "http://www.w3.org/2000/svg") {
        thrown++;
        throw new Error("figure broke");
      }
      return real(ns, tag);
    }) as typeof document.createElementNS);
    await home();
    await settle();
    expect(thrown, "the figure was rendered").toBeGreaterThan(0);
    await stillWorks();
  });

  it("AC-1 the page loads nothing from other sites", async () => {
    browserApis();
    const { api } = await home();
    for (const el of document.querySelectorAll("img,script,link,iframe,image,use")) {
      const src = el.getAttribute("src") ?? el.getAttribute("href") ?? "";
      expect(src).not.toMatch(/^(https?:)?\/\//);
    }
    expect(api.urls().every((u) => u.startsWith("http://127.0.0.1:8000/"))).toBe(true);
  });

  it("section 1: no new runtime dependency", () => {
    expect(Object.keys(pkg.dependencies).sort()).toEqual(
      ["react", "react-dom", "react-markdown", "remark-gfm"],
    );
  });
});

describe("AC-2 the frame and the address", () => {
  const onChat = () => {
    expect(tab("Chat")).toHaveAttribute("aria-current", "page");
    expect(tab("Plan")).not.toHaveAttribute("aria-current", "page");
    expect(chat()).not.toBeNull();
    expect(form()).toBeNull();
  };
  const onPlan = () => {
    expect(tab("Plan")).toHaveAttribute("aria-current", "page");
    expect(tab("Chat")).not.toHaveAttribute("aria-current", "page");
    expect(form()).not.toBeNull();
    expect(chat()).toBeNull();
  };
  const at = (search: string) => start({ search, toPlan: false });

  it("AC-2 the header has the name, the Major select and Chat then Plan", async () => {
    await at("?major=biology");
    expect(screen.getByRole("heading", { level: 1, name: "UW Advisor" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Major" })).toHaveValue("biology");
    const nav = within(screen.getByRole("navigation"));
    expect(nav.getAllByRole("button").map((b) => norm(b))).toEqual(["Chat", "Plan"]);
  });

  it.each(["?major=biology", "?major=biology&tab=x", "?major=biology&tab=",
    "?major=biology&tab=chat", "?major=biology&tab=PLAN"])(
    "AC-2 %s opens Chat",
    async (search) => {
      await at(search);
      onChat();
      expect(params().get("major")).toBe("biology");
    },
  );

  it("AC-2 ?tab=plan opens Plan", async () => {
    await at("?major=biology&tab=plan");
    onPlan();
    expect(params().get("tab")).toBe("plan");
    expect(params().get("major")).toBe("biology");
  });

  it("AC-2 clicking a section writes tab only for plan, keeping major and other parameters", async () => {
    await at("?major=biology&z=1");
    expect(params().has("tab")).toBe(false);
    fireEvent.click(tab("Plan"));
    await settle();
    onPlan();
    expect(params().getAll("tab")).toEqual(["plan"]);
    expect(params().get("major")).toBe("biology");
    expect(params().get("z")).toBe("1");
    fireEvent.click(tab("Chat"));
    await settle();
    onChat();
    expect(params().has("tab")).toBe(false);
    expect(params().get("major")).toBe("biology");
    expect(params().get("z")).toBe("1");
  });

  it("AC-2 an unknown tab value is gone after using the sections", async () => {
    await at("?major=cs&tab=x");
    fireEvent.click(tab("Plan"));
    fireEvent.click(tab("Chat"));
    await settle();
    expect(params().has("tab")).toBe(false);
  });

  it("AC-2 reloading keeps major and section, not the form", async () => {
    const first = await start({ search: "?major=biology", plan: () => okPlan(BASIC) });
    setSlider(18);
    fireEvent.click(ui.summer());
    fake();
    await build();
    vi.useRealTimers();
    first.view.unmount();
    expect(params().get("tab")).toBe("plan");
    const again = await start({ search: window.location.search, toPlan: false });
    onPlan();
    expect(screen.getByRole("combobox", { name: "Major" })).toHaveValue("biology");
    expect(slider()).toHaveValue("15");
    expect(ui.summer()).not.toBeChecked();
    expect(screen.queryByRole("table")).toBeNull();
    expect(ui.build()).toBeInTheDocument();
    expect(again.api.posts()).toHaveLength(0);
  });

  it("AC-2 switching majors keeps the section in the address", async () => {
    await start({ search: "?major=cs" });
    fake();
    await switchMajor("hcde");
    onPlan();
    expect(params().get("major")).toBe("hcde");
    expect(params().get("tab")).toBe("plan");
  });

  it("section 6: with ?tab=plan and no major, Plan opens after the major is chosen", async () => {
    const { api } = await start({ search: "?tab=plan", toPlan: false });
    expect(screen.getByRole("heading", { name: QUESTION })).toBeInTheDocument();
    expect(form()).toBeNull();
    fireEvent.click(button(HCDE_MAJOR.title));
    await settle();
    onPlan();
    expect(chat()).toBeNull();
    expect(params().get("major")).toBe("hcde");
    expect(params().get("tab")).toBe("plan");
    expect(api.posts()).toHaveLength(0);
  });

  it("section 3: moving around is not use, so switching asks nothing", async () => {
    await start({ search: "?major=biology", toPlan: false });
    fake();
    await click(button(BY_STEP));
    openGroup("Where you start");
    openGroup("What you've finished");
    await click(tab("Chat"));
    chooseMajor("cs");
    await tick();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("combobox", { name: "Major" })).toHaveValue("cs");
  });

  it.each([
    ["the slider", () => setSlider(16)],
    ["a select in the third group", () =>
      fireEvent.change(select("Which chemistry sequence do you want?"), {
        target: { value: "short" },
      })],
    ["summer", () => fireEvent.click(ui.summer())],
  ])("section 3: switching asks after a change of %s", async (_n, change) => {
    await start({ search: "?major=biology" });
    change();
    chooseMajor("cs");
    await settle();
    const dialog = screen.getByRole("dialog");
    expect(norm(dialog)).toContain("Switch to CS? This clears your chat and plan.");
  });
});

describe("AC-3 Build a plan step by step", () => {
  const empty = (opts = {}) => start({ search: "?major=cs", toPlan: false, ...opts });

  it.each(MAJORS)("AC-3 the empty chat of $id has the button", async (major) => {
    await start({ search: `?major=${major.id}`, toPlan: false });
    expect(within(chat()!).getByRole("button", { name: BY_STEP })).toBeEnabled();
    for (const e of major.examples) expect(button(e)).toBeEnabled();
  });

  it("AC-3 opens Plan, focuses its heading and sends nothing", async () => {
    const { api } = await empty();
    const before = api.fn.mock.calls.length;
    fireEvent.click(button(BY_STEP));
    await settle();
    expect(tab("Plan")).toHaveAttribute("aria-current", "page");
    expect(params().get("tab")).toBe("plan");
    expect(form()).not.toBeNull();
    expect(chat()).toBeNull();
    const focused = document.activeElement as HTMLElement;
    expect(focused).not.toBe(document.body);
    // the focused element is a heading of the Plan section, not the site's name
    expect(screen.getAllByRole("heading")).toContain(focused.closest("h2,h3,[role=heading]"));
    expect(focused.closest("[hidden]")).toBeNull();
    expect(api.fn.mock.calls.length).toBe(before);
  });

  it("AC-3 keeps a typed draft and the form", async () => {
    await empty();
    fireEvent.click(tab("Plan"));
    setSlider(17);
    fireEvent.click(tab("Chat"));
    const box = screen.getByRole("textbox", { name: "Message" });
    fireEvent.change(box, { target: { value: "half" } });
    fireEvent.click(button(BY_STEP));
    await settle();
    expect(slider()).toHaveValue("17");
    fireEvent.click(tab("Chat"));
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("half");
  });

  it("AC-3 the button is only in the empty chat, and returns after New chat", async () => {
    const d = deferred<Response>();
    await empty({ ask: () => d.promise });
    fireEvent.click(button("What do I need to take before CSE 332?"));
    await settle();
    expect(maybeButton(BY_STEP)).toBeNull();
    d.resolve(okStream(chatReply("an answer")));
    await settle();
    await settle();
    expect(maybeButton(BY_STEP)).toBeNull();
    fireEvent.click(button("New chat"));
    await settle();
    expect(button(BY_STEP)).toBeEnabled();
  });

  it("AC-22 the chat sends the same body as before", async () => {
    const { api } = await empty();
    fireEvent.click(button(CS_MAJOR.examples[1]));
    await settle();
    expect(api.bodies()).toEqual([{ question: CS_MAJOR.examples[1], major: "cs" }]);
  });
});
