/** specs/direct-from-code.md AC-15: tables and direct credit questions on the unchanged site. */
import { act, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../src/App";
import {
  chatReply, fireEvent, liveStream, mockApi, norm, okStream, screen, settle, waitFor, within,
  type ApiOpts,
} from "./helpers";

const TABLE = [
  "| Quarter | Courses | Credits |",
  "|---|---|---|",
  "| Autumn 2026 | CSE 122, MATH 124, MATH 208, 1 English Composition (C) course | 18 |",
  "| Winter 2030 | 3 free electives | 15 |",
  "| **Total** | | **176** [1] |",
].join("\n");
const CELLS = [
  ["Quarter", "Courses", "Credits"],
  ["Autumn 2026", "CSE 122, MATH 124, MATH 208, 1 English Composition (C) course", "18"],
  ["Winter 2030", "3 free electives", "15"],
  ["Total", "", "176 [1]"],
];
const CITE = { n: 1, kind: "tool", id: "t", title: "Degree planner: AU2026 to SP2030",
  source: null };
const QUESTION = "You said you have 28 credits in total, but the courses you listed and your " +
  "other credits add up to 38. Which is right?";

const chat = () => screen.getByRole("region", { name: "Chat" });
const box = () => within(chat()).getByRole("textbox", { name: "Message" });
const sendBtn = () => within(chat()).getByRole("button", { name: "Send" });
const log = () => within(chat()).getByRole("log", { name: "Conversation" });
const cells = () =>
  [...log().querySelectorAll("table tr")].map((r) => [...r.querySelectorAll("th, td")].map(norm));

async function flush(write: () => void = () => {}) {
  await act(async () => {
    write();
    for (let i = 0; i < 4; i++) await new Promise((r) => setTimeout(r, 0));
  });
}

async function start(opts: ApiOpts) {
  const api = mockApi(opts);
  const user = userEvent.setup();
  render(<App />);
  await waitFor(() => {
    if (!api.isCoursesSettled()) throw new Error("courses not settled");
  });
  await settle();
  const send = async (text: string) => {
    fireEvent.change(box(), { target: { value: text } });
    await user.click(sendBtn());
    await flush();
  };
  return { api, send };
}

describe("AC-15 the plan table", () => {
  it("AC-15 a table streamed in one delta renders as a table, during and after", async () => {
    const stream = liveStream();
    const { send } = await start({ ask: (_b, _i, init) => stream.respond(init) });
    await send("Plan it");
    const answer = `Here is your plan.\n\n${TABLE}\n\nGood luck.`;
    await flush(() => {
      stream.line({ type: "status", stage: "write" });
      stream.line({ type: "delta", text: `Here is your plan.\n\n${TABLE}\n\n` });
    });
    await waitFor(() => expect(cells()).toEqual(CELLS));
    expect(log().querySelector('[aria-busy="true"]')).not.toBeNull();
    await flush(() => {
      stream.line({ type: "delta", text: "Good luck." });
      stream.line({ type: "done", result: chatReply(answer, { citations: [CITE] }) });
      stream.close();
    });
    await waitFor(() => expect(log().querySelector('[aria-busy="true"]')).toBeNull());
    expect(log().querySelectorAll("table")).toHaveLength(1);
    expect(cells()).toEqual(CELLS);
    expect(norm(log())).toContain("Here is your plan.");
    expect(norm(log())).toContain("Good luck.");
    expect(norm(log())).toContain("[1] Degree planner: Autumn 2026 to Spring 2030");
    expect(norm(log())).not.toContain("|---");
    expect(norm(log())).not.toContain("**");
  });
});

describe("AC-15 the direct credit question", () => {
  it("AC-15 a clarify answer without deltas is shown, and goes into the history", async () => {
    const { api, send } = await start({
      ask: (_b, i) => okStream(i === 0
        ? chatReply(QUESTION, { status: "clarify" })
        : chatReply("next reply")),
    });
    await send("I have 28 credits");
    await waitFor(() => expect(norm(log())).toContain(QUESTION));
    expect(log().querySelector('[aria-busy="true"]')).toBeNull();
    expect(norm(log())).not.toContain("Sources");
    expect(within(chat()).queryByRole("button", { name: "Try again" })).toBeNull();
    await send("38");
    expect(api.bodies()[1]).toEqual({
      question: "38",
      major: "cs",
      history: [
        { role: "user", content: "I have 28 credits" },
        { role: "assistant", content: QUESTION },
      ],
    });
  });
});
