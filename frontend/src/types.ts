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

export interface Infeasible {
  message: string;
  unscheduled: string[];
  unscheduled_slots: string[];
}

export type PlanRequest = {
  start: string;
  graduate_by: string;
  completed: string[];
  max_credits: number;
  include_summer: boolean;
  completed_credits?: Record<string, number>;
  starting_points?: Record<string, string>;
};
