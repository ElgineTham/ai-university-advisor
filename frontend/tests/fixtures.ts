export const BASE = "http://127.0.0.1:8000";

export const MINI_COURSES = [
  { id: "CSE 121", title: "Introduction to Computer Programming I", credits: 4 },
  { id: "CSE 122", title: "Introduction to Computer Programming II", credits: 4 },
  { id: "CSE 123", title: "Introduction to Computer Programming III", credits: 4 },
  { id: "CSE 311", title: "Foundations of Computing I", credits: 4 },
  { id: "MATH 124", title: "Calculus with Analytic Geometry I", credits: 5 },
];

export const PLAN_A = {
  degree_name: "Mini CS",
  quarters: [
    { term: "AU2026", courses: ["CSE 121", "MATH 124"], slots: ["A&H"], credits: 14 },
    { term: "WI2027", courses: [] as string[], slots: ["AoI", "ELECTIVE", "ELECTIVE"], credits: 15 },
    { term: "SP2027", courses: ["CSE 311"], slots: [] as string[], credits: 4 },
  ],
  ignored_completed: [] as string[],
  total_credits: 33,
};

export const feasible = (plan: unknown) => ({ feasible: true, plan });

export const INFEASIBLE = {
  feasible: false,
  message: "x",
  unscheduled: ["CSE 421"],
  unscheduled_slots: ["A&H", "ELECTIVE", "ELECTIVE"],
};

// GET /starting-points body for the real CS degree.
export const PROGRAMMING = {
  id: "programming",
  question: "Where are you starting in programming?",
  default: "CSE 121",
  options: [
    { course: "CSE 121", label: "New to programming" },
    { course: "CSE 122", label: "Some experience" },
    { course: "CSE 123", label: "A lot of experience" },
  ],
};

export const DETAILS_311 = {
  id: "CSE 311",
  title: "Foundations of Computing I",
  credits: 4,
  prereqs: [["CSE 123", "CSE 143"], ["MATH 124"]],
  offered: ["AU", "WI", "SP"],
  gen_ed: ["RSN"],
  unlocks: ["CSE 312", "CSE 332"],
  recommended: [] as string[][],
};

export const AREA_LABELS = [
  "English Composition",
  "Reasoning",
  "Additional Writing",
  "Arts and Humanities",
  "Social Sciences",
  "Natural Sciences",
  "Areas of Inquiry (any of A&H, SSc, NSc)",
  "Diversity",
];
export const AREA_CODES = ["C", "RSN", "W", "A&H", "SSc", "NSc", "AoI", "DIV"];
