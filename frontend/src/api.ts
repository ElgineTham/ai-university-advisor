import type {
  Answer,
  AskRequest,
  CourseDetail,
  CourseSummary,
  Infeasible,
  Major,
  PickedSequence,
  Plan,
  PlanRequest,
} from "./types";

const fromEnv = import.meta.env.VITE_API_URL as string | undefined;

export const API_BASE: string = fromEnv ? fromEnv : "http://127.0.0.1:8000";

export type PlanOutcome =
  | { kind: "plan"; plan: Plan; sequences?: PickedSequence[] }
  | { kind: "infeasible"; data: Infeasible }
  | { kind: "error"; message: string };

export async function fetchCourses(): Promise<CourseSummary[]> {
  const res = await fetch(API_BASE + "/courses");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  return data.courses;
}

export async function fetchMajors(): Promise<Major[]> {
  const res = await fetch(API_BASE + "/majors");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!Array.isArray(data.majors) || data.majors.length === 0) throw new Error("No majors");
  return data.majors;
}

export async function fetchCourse(id: string): Promise<CourseDetail> {
  const res = await fetch(API_BASE + "/courses/" + encodeURIComponent(id));
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function requestPlan(body: PlanRequest): Promise<PlanOutcome> {
  let res: Response;
  try {
    res = await fetch(API_BASE + "/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    return { kind: "error", message: `Can't reach the planner API at ${API_BASE}. Is it running?` };
  }
  const generic = `Something went wrong (HTTP ${res.status}).`;
  if (res.status === 422 || res.status === 404) {
    try {
      const data = await res.json();
      if (data && typeof data.message === "string" && data.message) {
        return { kind: "error", message: data.message };
      }
    } catch {
      /* fall through */
    }
    return { kind: "error", message: generic };
  }
  if (!res.ok) return { kind: "error", message: generic };
  try {
    const data = await res.json();
    if (data.feasible === false) {
      return {
        kind: "infeasible",
        data: {
          message: data.message,
          unscheduled: data.unscheduled ?? [],
          unscheduled_slots: data.unscheduled_slots ?? [],
        },
      };
    }
    return { kind: "plan", plan: data.plan, ...(data.sequences && { sequences: data.sequences }) };
  } catch {
    return { kind: "error", message: generic };
  }
}

export type AskOutcome = { kind: "answer"; answer: Answer } | { kind: "error"; message: string };

const ASK_STATUSES = ["answered", "clarify", "refused", "chat"];

function isAnswer(data: any): data is Answer {
  return (
    typeof data?.answer === "string" &&
    data.answer.trim() !== "" &&
    ASK_STATUSES.includes(data.status) &&
    Array.isArray(data.citations) &&
    data.citations.every(
      (c: any) =>
        typeof c?.n === "number" &&
        typeof c.title === "string" &&
        (c.source === null || typeof c.source === "string"),
    )
  );
}

const GENERIC: AskOutcome = { kind: "error", message: "Something went wrong. Please try again." };
const NOT_SET_UP: AskOutcome = {
  kind: "error",
  message: "The advisor isn't set up yet. Add an API key on the server.",
};

export interface StreamHandlers {
  onStatus: (stage: string) => void;
  onDelta: (text: string) => void;
}

/** Handles one line of the reply. Returns the outcome if it was the last line. */
function readLine(line: string, handlers: StreamHandlers): AskOutcome | undefined {
  if (!line.trim()) return undefined;
  let event: any;
  try {
    event = JSON.parse(line);
  } catch {
    return GENERIC;
  }
  if (event?.type === "status" && typeof event.stage === "string") {
    handlers.onStatus(event.stage);
    return undefined;
  }
  if (event?.type === "delta" && typeof event.text === "string") {
    if (event.text) handlers.onDelta(event.text);
    return undefined;
  }
  if (event?.type === "done" && isAnswer(event.result)) return { kind: "answer", answer: event.result };
  if (event?.type === "error" && event.error === "llm_not_configured") return NOT_SET_UP;
  return GENERIC;
}

/** Reads newline-delimited JSON; a chunk may end anywhere, even inside a character. */
async function readLines(
  body: ReadableStream<Uint8Array>,
  signal: AbortSignal,
  handlers: StreamHandlers,
): Promise<AskOutcome> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (signal.aborted) return GENERIC;
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      // The last piece is unfinished, unless nothing more is coming.
      buffer = done ? "" : lines.pop()!;
      for (const line of lines) {
        const outcome = readLine(line, handlers);
        if (outcome) return outcome;
      }
      if (done) return GENERIC;
    }
  } catch {
    return GENERIC;
  } finally {
    reader.cancel().catch(() => {});
  }
}

export async function streamAnswer(
  body: AskRequest,
  signal: AbortSignal,
  handlers: StreamHandlers,
): Promise<AskOutcome> {
  let res: Response;
  try {
    res = await fetch(API_BASE + "/ask/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch {
    return { kind: "error", message: "Can't reach the advisor. Is the API running?" };
  }
  if (res.status === 200) return res.body ? readLines(res.body, signal, handlers) : GENERIC;
  let data: any;
  try {
    data = await res.json();
  } catch {
    return GENERIC;
  }
  if (data?.error === "llm_not_configured") return NOT_SET_UP;
  if (res.status === 422 && typeof data?.message === "string" && data.message) {
    return { kind: "error", message: data.message };
  }
  return GENERIC;
}
