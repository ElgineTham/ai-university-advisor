import { slotName, termLabel } from "./labels";
import type { Plan } from "./types";

function field(value: string): string {
  return /[",\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

export function planToCsv(plan: Plan): string {
  const lines = ["Quarter,Courses,Gen-ed and electives,Credits"];
  for (const q of plan.quarters) {
    lines.push(
      [
        field(termLabel(q.term)),
        field(q.courses.join("; ")),
        field(q.slots.map(slotName).join("; ")),
        String(q.credits),
      ].join(","),
    );
  }
  lines.push(`Total,,,${plan.total_credits}`);
  return lines.join("\n");
}
