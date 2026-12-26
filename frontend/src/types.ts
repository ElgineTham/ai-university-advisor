export interface Quarter {
  term: string;
  courses: string[];
  slots: string[];
  credits: number;
}

export interface Plan {
  degree_name: string;
  quarters: Quarter[];
  ignored_completed: string[];
  total_credits: number;
  overlaps?: { course: string; with: string }[];
  admission?: { path: string; assumed: boolean; opens: string | null };
  suggested?: string[];
}

export interface CourseSummary {
  id: string;
  title: string;
  credits: number;
}

export interface CourseDetail {
  id: string;
  title: string;
  credits: number;
  prereqs: string[][];
  recommended?: string[][];
  offered: string[];
  gen_ed: string[];
  unlocks: string[];
}

export interface StartingPoint {
  id: string;
  question: string;
  default: string;
  options: { course: string; label: string }[];
}

/** A course sequence the student is asked about. Without a choice, the planner picks one. */
export interface SequenceQuestion {
  id: string;
  question: string;
  choices: { id: string; label: string }[];
}

/** What the planner picked for such a sequence. */
export interface PickedSequence {
  id: string;
  choice: string;
  option: string;
  label: string;
  assumed: boolean;
}

/** One entry of GET /majors. */
export interface Major {
  id: string;
  short: string;
  title: string;
  draft: boolean;
  /** Credits of a foreign language the degree needs, at most. */
  foreign_language: number | null;
  examples: string[];
  advising: { label: string; url: string };
  starting_points: StartingPoint[];
  sequences?: SequenceQuestion[];
  admission: { question: string; default: string; options: { id: string; label: string }[] } | null;
  /** The gen-ed areas this degree has. */
  areas: Area[];
}

export interface Area {
  code: string;
  name: string;
}

export interface Infeasible {
  message: string;
  unscheduled: string[];
  unscheduled_slots: string[];
}

export type PlanRequest = {
  major: string;
  start: string;
  graduate_by: string;
  completed: string[];
  max_credits: number;
  include_summer: boolean;
  completed_credits?: Record<string, number>;
  starting_points?: Record<string, string>;
  sequences?: Record<string, string>;
  admission?: string;
};

export interface Citation {
  n: number;
  title: string;
  source: string | null;
}

export interface Answer {
  answer: string;
  status: "answered" | "clarify" | "refused" | "chat";
  refusal_reason?: string | null;
  citations: Citation[];
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export type AskRequest = {
  major: string;
  question: string;
  history?: ChatMessage[];
};
