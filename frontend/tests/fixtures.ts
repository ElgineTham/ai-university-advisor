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

// The CS starting point, as GET /majors returns it in `starting_points`.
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

// GET /majors entries (specs/major-choice.md, section 2): `areas` is [{code, name}].
export const CS_AREAS = AREA_CODES.map((code, i) => ({ code, name: AREA_LABELS[i] }));
export const HCDE_AREAS = [
  { code: "C", name: "English Composition" },
  { code: "W", name: "Writing" },
  { code: "A&H", name: "Arts and Humanities" },
  { code: "SSc", name: "Social Sciences" },
  { code: "AoI", name: "Additional Arts and Humanities or Social Sciences" },
  { code: "DIV", name: "Diversity" },
];
export const CS_MAJOR = {
  id: "cs",
  short: "CS",
  title: "Computer Science",
  draft: false,
  examples: [
    "I'm new to programming. Make me a plan from autumn 2026 to spring 2030.",
    "What do I need to take before CSE 332?",
    "How do I apply to the CS major?",
  ],
  advising: {
    label: "Contact Allen School advising",
    url: "https://www.cs.washington.edu/academics/undergraduate/advising/",
  },
  starting_points: [PROGRAMMING] as unknown[],
  admission: null,
  areas: CS_AREAS,
};

export const HCDE_MAJOR = {
  id: "hcde",
  short: "HCDE",
  title: "Human Centered Design & Engineering",
  draft: true,
  examples: [
    "Make me a plan from autumn 2026 to spring 2030 with 18 credits a quarter.",
    "What do I need to take before HCDE 310?",
    "How do I apply to the HCDE major?",
  ],
  advising: { label: "Contact HCDE advising", url: "https://www.hcde.washington.edu/advising" },
  starting_points: [] as unknown[],
  admission: {
    question: "Are you already admitted to HCDE?",
    default: "other",
    options: [
      { id: "admitted", label: "Yes, I'm in HCDE" },
      { id: "engineering", label: "I'm in Engineering Undeclared" },
      { id: "other", label: "Not yet, I'm in another major or undecided" },
    ],
  },
  areas: HCDE_AREAS,
};
