import type {
  Answer,
  AskRequest,
  CourseDetail,
  CourseSummary,
  Infeasible,
  Plan,
  PlanRequest,
  StartingPoint,
} from "./types";

const fromEnv = import.meta.env.VITE_API_URL as string | undefined;

export const API_BASE: string = fromEnv ? fromEnv : "http://127.0.0.1:8000";

export type PlanOutcome =
  | { kind: "plan"; plan: Plan }
  | { kind: "infeasible"; data: Infeasible }
  | { kind: "error"; message: string };

export async function fetchCourses(): Promise<CourseSummary[]> {
  const res = await fetch(API_BASE + "/courses");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  return data.courses;
}

export async function fetchStartingPoints(): Promise<StartingPoint[]> {
  const res = await fetch(API_BASE + "/starting-points");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  return Array.isArray(data.starting_points) ? data.starting_points : [];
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
    return { kind: "plan", plan: data.plan };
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

export async function requestAnswer(body: AskRequest): Promise<AskOutcome> {
  let res: Response;
  try {
    res = await fetch(API_BASE + "/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    return { kind: "error", message: "Can't reach the advisor. Is the API running?" };
  }
  const generic: AskOutcome = { kind: "error", message: "Something went wrong. Please try again." };
  let data: any;
  try {
    data = await res.json();
  } catch {
    return generic;
  }
  if (res.status === 200) return isAnswer(data) ? { kind: "answer", answer: data } : generic;
  if (data?.error === "llm_not_configured") {
    return { kind: "error", message: "The advisor isn't set up yet. Add an API key on the server." };
  }
  if (res.status === 422 && typeof data?.message === "string" && data.message) {
    return { kind: "error", message: data.message };
  }
  return generic;
}
