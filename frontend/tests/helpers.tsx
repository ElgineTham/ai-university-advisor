import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, vi } from "vitest";
import App from "../src/App";
import {
  BASE, CS_MAJOR, DETAILS_311, HCDE_MAJOR, MINI_COURSES, PLAN_A, PROGRAMMING, feasible,
} from "./fixtures";
import { tracking } from "./tracking";

export type User = ReturnType<typeof userEvent.setup>;

export function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}
export const okJson = (body: unknown) => jsonResponse(200, body);

export function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

export interface ApiOpts {
  courses?: unknown[] | "http500" | "reject";
  plan?: (body: any, callIndex: number) => Response | Promise<Response>;
  details?: (id: string) => Response | Promise<Response>;
  /** The CS major's `starting_points` in the default GET /majors body. */
  startingPoints?: unknown[];
  /** GET /majors: the list of majors, a failure, or a response per call. */
  majors?: unknown[] | "http500" | "reject" | ((callIndex: number) => Response | Promise<Response>);
  /** Answers POST /ask/stream (specs/orchestrator.md): see okStream, errorStream, liveStream. */
  ask?: (body: any, callIndex: number, init: RequestInit) => Response | Promise<Response>;
}

/** A 200 NDJSON response whose whole body is these lines. */
export function ndjson(...lines: unknown[]): Response {
  return new Response(lines.map((l) => JSON.stringify(l) + "\n").join(""), {
    status: 200,
    headers: { "Content-Type": "application/x-ndjson" },
  });
}
/** A stream holding only the final result: a reply without deltas. */
export const okStream = (result: unknown) => ndjson({ type: "done", result });
export const errorStream = (error: string, message: string) =>
  ndjson({ type: "error", error, message });

/** A response body the test writes to piece by piece, and can break or see aborted. */
export function liveStream({ honorAbort = true } = {}) {
  let ctrl!: ReadableStreamDefaultController<Uint8Array>;
  let open = true;
  let signal: AbortSignal | undefined;
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      ctrl = c;
    },
    cancel() {
      open = false;
    },
  });
  const enc = new TextEncoder();
  const bytes = (b: Uint8Array) => {
    if (open) ctrl.enqueue(b);
  };
  return {
    respond(init?: RequestInit): Response {
      signal = init?.signal ?? undefined;
      if (honorAbort) {
        signal?.addEventListener("abort", () => {
          if (!open) return;
          open = false;
          ctrl.error(new DOMException("The operation was aborted.", "AbortError"));
        });
      }
      return new Response(body, {
        status: 200,
        headers: { "Content-Type": "application/x-ndjson" },
      });
    },
    signal: () => signal,
    bytes,
    text: (t: string) => bytes(enc.encode(t)),
    line: (l: unknown) => bytes(enc.encode(JSON.stringify(l) + "\n")),
    close() {
      if (!open) return;
      open = false;
      ctrl.close();
    },
    fail() {
      if (!open) return;
      open = false;
      ctrl.error(new TypeError("network error"));
    },
  };
}

/** A well-formed result: the POST /ask 200 body, and the `result` of a done line. */
export const chatReply = (answer: string, extra: Record<string, unknown> = {}) => ({
  answer,
  status: "answered",
  refused: false,
  refusal_reason: null,
  citations: [] as unknown[],
  retrieved: [] as unknown[],
  tool_calls: [] as unknown[],
  ...extra,
});

export function mockApi(opts: ApiOpts = {}) {
  let planCalls = 0;
  let askCalls = 0;
  let coursesSettled = false;
  let majorsCalls = 0;
  let majorsSettled = false;
  const fn = vi.fn(async (input: any, init?: any) => {
    const url = typeof input === "string" ? input : (input?.url ?? String(input));
    const method = String(init?.method ?? "GET").toUpperCase();
    if (method === "GET" && url === `${BASE}/courses`) {
      try {
        const c = opts.courses ?? MINI_COURSES;
        if (c === "reject") throw new TypeError("Failed to fetch");
        if (c === "http500") return jsonResponse(500, { error: "boom", message: "boom" });
        return okJson({ courses: c });
      } finally {
        coursesSettled = true;
      }
    }
    if (method === "GET" && url === `${BASE}/majors`) {
      const idx = majorsCalls++;
      try {
        const m = opts.majors ?? [
          { ...CS_MAJOR, starting_points: opts.startingPoints ?? [PROGRAMMING] },
          HCDE_MAJOR,
        ];
        if (typeof m === "function") return await m(idx);
        if (m === "reject") throw new TypeError("Failed to fetch");
        if (m === "http500") return jsonResponse(500, { error: "boom", message: "boom" });
        return okJson({ majors: m });
      } finally {
        majorsSettled = true;
      }
    }
    if (method === "GET" && url.startsWith(`${BASE}/courses/`)) {
      const id = decodeURIComponent(url.slice(`${BASE}/courses/`.length));
      return (opts.details ?? (() => okJson(DETAILS_311)))(id);
    }
    if (method === "POST" && url === `${BASE}/plan`) {
      const body = JSON.parse(init.body);
      const idx = planCalls++;
      return (opts.plan ?? (() => okJson(feasible(PLAN_A))))(body, idx);
    }
    if (method === "POST" && url === `${BASE}/ask/stream`) {
      const body = JSON.parse(init.body);
      const idx = askCalls++;
      return (opts.ask ?? (() => okStream(chatReply("ok"))))(body, idx, init);
    }
    tracking.unexpected.push(`${method} ${url}`);
    throw new TypeError("unexpected request " + method + " " + url);
  });
  vi.stubGlobal("fetch", fn);
  const isPost = (c: any[]) => String(c[1]?.method ?? "GET").toUpperCase() === "POST";
  return {
    fn,
    /** Both page-load requests, /courses and /majors, have been answered. */
    isCoursesSettled: () => coursesSettled && majorsSettled,
    urls: () => fn.mock.calls.map((c: any[]) => String(c[0])),
    posts: () => fn.mock.calls.filter(isPost) as any[][],
    bodies: () => fn.mock.calls.filter(isPost).map((c: any[]) => JSON.parse(c[1].body)),
  };
}

export async function settle() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

export async function setupApp(opts: ApiOpts = {}) {
  const api = mockApi(opts);
  const user = userEvent.setup();
  render(<App />);
  await waitFor(() => {
    if (!api.isCoursesSettled()) throw new Error("courses not requested/settled yet");
  });
  await settle();
  // The chat is the home page; the plan form lives on its own tab.
  await user.click(screen.getByRole("button", { name: "Plan" }));
  return { api, user };
}

// specs/website-redesign.md, section 5: the settings are in three groups, one open at a time.
export const GROUPS = ["When", "What you've finished", "Where you start"] as const;
export type Group = (typeof GROUPS)[number];

export const groupButton = (g: Group) =>
  screen
    .queryAllByRole("button", { name: new RegExp(`^${g}\\b`) })
    .find((b) => b.hasAttribute("aria-expanded"));

/** Open a settings group if it is there and closed. */
export function openGroup(g: Group): boolean {
  const b = groupButton(g);
  if (!b) return false;
  if (b.getAttribute("aria-expanded") !== "true") fireEvent.click(b);
  return true;
}

/** The first result of `query`, opening the groups one after another until there is one. */
export function findInGroups<T>(query: () => T | null): T | null {
  let found = query();
  for (const g of GROUPS) {
    if (found) break;
    if (openGroup(g)) found = query();
  }
  return found;
}

/** A select by its label, wherever it is in the settings. */
export const selectIn = (name: string) =>
  findInGroups(() => screen.queryByRole("combobox", { name })) as HTMLSelectElement | null;

const inGroup = <T,>(g: Group, get: () => T): T => {
  openGroup(g);
  return get();
};
const when = (label: string) => () =>
  inGroup("When", () => screen.getByLabelText(label) as HTMLSelectElement);
const finished = <T,>(get: () => T) => () => inGroup("What you've finished", get);

export const ui = {
  build: () => screen.getByRole("button", { name: "Build plan" }),
  combo: finished(() => screen.getByRole("combobox", { name: "Courses already taken" })),
  maxCredits: () => screen.getByRole("slider", { name: "Credits per quarter" }),
  total: finished(() =>
    screen.getByRole("spinbutton", { name: "Credits already earned elsewhere" })),
  advanced: finished(() => screen.getByRole("button", { name: "Advanced" })),
  area: (label: string) =>
    inGroup("What you've finished", () => screen.getByRole("spinbutton", { name: label })),
  summer: () => screen.getByRole("checkbox", { name: "Include summer quarters" }),
  startQ: when("Start quarter"),
  startY: when("Start year"),
  gradQ: when("Graduate by quarter"),
  gradY: when("Graduate by year"),
  results: () => screen.getByRole("region", { name: "Results" }),
};

/** A class's button in the plan: its name is the id and the title (section 9). */
export const classButton = (id: string) =>
  within(within(ui.results()).getByRole("table")).getByRole("button", {
    name: new RegExp(`^${id}(?![\\w])`),
  });

/**
 * Wait for the `n`th POST (a change is sent 400 ms later), then stay quiet for longer than that:
 * there must be exactly `n`. Real timers.
 */
export async function posted(api: { posts: () => unknown[] }, n: number) {
  await waitFor(() => {
    if (api.posts().length < n) throw new Error(`only ${api.posts().length} of ${n} requests`);
  }, { timeout: 3000 });
  await act(async () => {
    await new Promise((r) => setTimeout(r, 650));
  });
  await settle();
  expect(api.posts(), "no request after the expected ones").toHaveLength(n);
}

export function setNum(el: HTMLElement, value: string | number) {
  fireEvent.change(el, { target: { value: String(value) } });
}

export const norm = (el: Element | null | undefined) =>
  (el?.textContent ?? "").replace(/\s+/g, " ").trim();

export function optionNames(): string[] {
  const lb = screen.queryByRole("listbox");
  return lb ? within(lb).queryAllByRole("option").map((o) => norm(o)) : [];
}

export async function typeQuery(user: User, q: string) {
  await user.clear(ui.combo());
  await user.type(ui.combo(), q);
}

export async function pick(user: User, query: string, id: string) {
  await typeQuery(user, query);
  const lb = screen.getByRole("listbox");
  const opt = within(lb)
    .getAllByRole("option")
    .find((o) => norm(o).startsWith(id));
  if (!opt) throw new Error("option not offered: " + id);
  await user.click(opt);
}

export async function built(user: User) {
  await user.click(ui.build());
  await screen.findByRole("heading", { level: 2, name: "Your plan" });
}

export async function openDetails(user: User, id = "CSE 311") {
  await built(user);
  await user.click(classButton(id));
  // Section 10: the details are a region beside the plan, not a dialog.
  return screen.findByRole("region", { name: new RegExp(`^${id}(?![\\w])`) });
}

export function readBlob(b: Blob): Promise<string> {
  if (typeof (b as any).text === "function") return (b as any).text();
  return new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(String(r.result));
    r.onerror = () => rej(r.error);
    r.readAsText(b);
  });
}

export function occurrences(text: string, sub: string) {
  return text.split(sub).length - 1;
}

export { screen, within, waitFor, fireEvent };
