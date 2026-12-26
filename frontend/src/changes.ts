import type { Plan } from "./types";

export interface Changes {
  sentence: string;
  marks: Map<string, "New" | "Moved">;
}

function terms(plan: Plan): Map<string, string> {
  return new Map(plan.quarters.flatMap((q) => q.courses.map((c): [string, string] => [c, q.term])));
}

/** The gen-eds and electives of each quarter, in a form that can be compared. */
function slots(plan: Plan): string {
  return JSON.stringify(plan.quarters.filter((q) => q.slots.length > 0).map((q) => [q.term, [...q.slots].sort()]));
}

/** What differs between the plan last shown and the new one. */
export function compare(before: Plan, after: Plan): Changes {
  const old = terms(before);
  const now = terms(after);
  const marks: Changes["marks"] = new Map();
  let added = 0;
  let moved = 0;
  for (const [course, term] of now) {
    if (!old.has(course)) {
      marks.set(course, "New");
      added++;
    } else if (old.get(course) !== term) {
      marks.set(course, "Moved");
      moved++;
    }
  }
  const removed = [...old.keys()].filter((c) => !now.has(c)).length;
  const parts = (
    [
      [added, "added"],
      [removed, "removed"],
      [moved, "moved"],
    ] as const
  ).filter(([n]) => n > 0);
  if (parts.length === 0) {
    return { sentence: slots(before) === slots(after) ? "Same plan as before." : "Only gen-eds and electives changed.", marks };
  }
  const noun = parts[0][0] === 1 ? "class" : "classes";
  const sentence = parts.map(([n, what], i) => (i === 0 ? `${n} ${noun} ${what}` : `${n} ${what}`)).join(", ");
  return { sentence: `${sentence}.`, marks };
}
