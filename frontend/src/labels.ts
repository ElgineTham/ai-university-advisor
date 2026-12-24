import type { Area } from "./types";

export const TERM_NAMES: Record<string, string> = {
  AU: "Autumn",
  WI: "Winter",
  SP: "Spring",
  SU: "Summer",
};

export const QUARTER_CODES = ["AU", "WI", "SP", "SU"] as const;

/** Gen-ed areas a student can enter credit for, in display order. */
export const AREA_CODES = ["C", "RSN", "W", "A&H", "SSc", "NSc", "AoI", "DIV"] as const;
export type AreaCode = (typeof AREA_CODES)[number];

/** Names for codes the major has no name for. */
const SLOT_NAMES: Record<string, string> = {
  C: "English Composition",
  RSN: "Reasoning",
  W: "Writing",
  "A&H": "Arts and Humanities",
  SSc: "Social Sciences",
  NSc: "Natural Sciences",
  AoI: "Areas of Inquiry",
  DIV: "Diversity",
  ELECTIVE: "Free elective",
};

/** The major's name for a gen-ed code, else the usual one. An unknown code is returned unchanged. */
export function slotName(code: string, areas: Area[]): string {
  const area = areas.find((a) => a.code === code);
  if (area) return area.name;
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
