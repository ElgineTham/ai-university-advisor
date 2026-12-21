export const TERM_NAMES: Record<string, string> = {
  AU: "Autumn",
  WI: "Winter",
  SP: "Spring",
  SU: "Summer",
};

export const QUARTER_CODES = ["AU", "WI", "SP", "SU"] as const;

export const SLOT_NAMES: Record<string, string> = {
  C: "English Composition",
  RSN: "Reasoning",
  W: "Additional Writing",
  "A&H": "Arts and Humanities",
  SSc: "Social Sciences",
  NSc: "Natural Sciences",
  AoI: "Areas of Inquiry (any of A&H, SSc, NSc)",
  DIV: "Diversity",
  ELECTIVE: "Free elective",
};

/** Gen-ed areas a student can enter credit for, in display order. */
export const AREA_CODES = ["C", "RSN", "W", "A&H", "SSc", "NSc", "AoI", "DIV"] as const;
export type AreaCode = (typeof AREA_CODES)[number];

export function slotName(code: string): string {
  return Object.prototype.hasOwnProperty.call(SLOT_NAMES, code) ? SLOT_NAMES[code] : code;
}

export function termName(code: string): string {
  return Object.prototype.hasOwnProperty.call(TERM_NAMES, code) ? TERM_NAMES[code] : code;
}

/** "AU2026" becomes "Autumn 2026". Anything else is returned unchanged. */
export function termLabel(term: string): string {
  const m = /^(AU|WI|SP|SU)(\d{4})$/.exec(term);
  return m ? `${TERM_NAMES[m[1]]} ${m[2]}` : term;
}
