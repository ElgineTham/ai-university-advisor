import { planToCsv } from "./csv";
import { slotName, termLabel } from "./labels";
import type { Infeasible, Plan } from "./types";

export type ResultState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "plan"; plan: Plan }
  | { kind: "infeasible"; data: Infeasible }
  | { kind: "error"; message: string };

interface Props {
  state: ResultState;
  raiseTo: number | null;
  canGraduateLater: boolean;
  onRaise: (to: number) => void;
  onGraduateLater: () => void;
  onOpenCourse: (id: string, opener: HTMLElement) => void;
}

const LOAD_SCALE = 20;

function groupSlots(slots: string[]): string {
  const order: string[] = [];
  const counts = new Map<string, number>();
  for (const s of slots) {
    if (!counts.has(s)) order.push(s);
    counts.set(s, (counts.get(s) ?? 0) + 1);
  }
  return order
    .map((s) => {
      const n = counts.get(s) ?? 0;
      return n > 1 ? `${slotName(s)} ×${n}` : slotName(s);
    })
    .join(", ");
}

function download(plan: Plan) {
  const blob = new Blob([planToCsv(plan)], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "uw-course-plan.csv";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL?.(url), 1000);
}

function PlanView({ plan, onOpenCourse }: { plan: Plan; onOpenCourse: Props["onOpenCourse"] }) {
  const n = plan.quarters.length;
  const planned = new Set(plan.quarters.flatMap((q) => q.courses));
  const overlapNotes = plan.overlaps?.map((o) => (
    <p className="note" key={`${o.course}|${o.with}`}>
      {planned.has(o.course)
        ? `${o.course} overlaps with ${o.with}. UW doesn't give full credit for both, so check with an adviser whether you need both.`
        : `${o.course} and ${o.with} overlap. UW doesn't give full credit for both, so we counted only one.`}
    </p>
  ));
  return (
    <>
      <h2>Your plan</h2>
      {n === 0 ? (
        <>
          <p className="summary">You've already met every requirement. Nothing left to plan.</p>
          {overlapNotes}
        </>
      ) : (
        <>
          <p className="summary">{`${plan.total_credits} credits planned over ${n} ${n === 1 ? "quarter" : "quarters"}`}</p>
          <div className="table-wrap" role="region" aria-label="Quarter-by-quarter plan" tabIndex={0}>
            <table className="plan" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th role="columnheader" scope="col">Quarter</th>
                  <th role="columnheader" scope="col">Courses</th>
                  <th role="columnheader" scope="col">Gen-ed and electives</th>
                  <th role="columnheader" scope="col">Credits</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {plan.quarters.map((q, i) => (
                  <tr role="row" key={q.term + i} className={i > 0 && q.term.startsWith("AU") ? "year-start" : undefined}>
                    <td role="cell" className="quarter">{termLabel(q.term)}</td>
                    <td role="cell">
                      {q.courses.length === 0 ? (
                        <span className="none">No classes</span>
                      ) : (
                        <span className="course-list">
                          {q.courses.map((c) => (
                            <button
                              key={c}
                              type="button"
                              className="course"
                              onClick={(e) => onOpenCourse(c, e.currentTarget)}
                            >
                              {c}
                            </button>
                          ))}
                        </span>
                      )}
                    </td>
                    <td role="cell">
                      <ul className="slots">
                        {q.slots.map((s, j) => (
                          <li key={j}>{slotName(s)}</li>
                        ))}
                      </ul>
                    </td>
                    <td role="cell" className="credits">
                      <span>{q.credits}</span>
                      <span className="load" aria-hidden="true">
                        <span style={{ width: `${Math.min(100, (q.credits / LOAD_SCALE) * 100)}%` }} />
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {plan.ignored_completed.length > 0 && (
            <p className="note">{`Not in the CS course list, ignored: ${plan.ignored_completed.join(", ")}`}</p>
          )}
          {overlapNotes}
          <button type="button" className="secondary" onClick={() => download(plan)}>
            Download CSV
          </button>
        </>
      )}
    </>
  );
}

export default function Results({
  state,
  raiseTo,
  canGraduateLater,
  onRaise,
  onGraduateLater,
  onOpenCourse,
}: Props) {
  let body;
  switch (state.kind) {
    case "idle":
      return (
        <section aria-label="Results" className="results">
          <p className="empty">
            Choose your quarters and the courses you've finished, then build a plan. Your quarter-by-quarter schedule
            will appear here.
          </p>
        </section>
      );
    case "loading":
      body = <p className="empty">Building your plan…</p>;
      break;
    case "plan":
      body = <PlanView plan={state.plan} onOpenCourse={onOpenCourse} />;
      break;
    case "error":
      body = (
        <div role="alert" className="alert">
          <p>{state.message}</p>
        </div>
      );
      break;
    case "infeasible":
      body = (
        <div role="alert" className="alert">
          <h2>This plan doesn't fit</h2>
          {state.data.unscheduled.length > 0 && (
            <p>{`Courses that didn't fit: ${state.data.unscheduled.join(", ")}`}</p>
          )}
          {state.data.unscheduled_slots.length > 0 && (
            <p>{`Gen-ed and elective slots that didn't fit: ${groupSlots(state.data.unscheduled_slots)}`}</p>
          )}
          <p>Try more credits per quarter or a later graduation date.</p>
          <div className="actions">
            {raiseTo !== null && (
              <button type="button" className="secondary" onClick={() => onRaise(raiseTo)}>
                {`Raise max credits to ${raiseTo}`}
              </button>
            )}
            {canGraduateLater && (
              <button type="button" className="secondary" onClick={onGraduateLater}>
                Graduate one quarter later
              </button>
            )}
          </div>
        </div>
      );
      break;
  }
  return (
    <section aria-label="Results" className="results">
      {body}
    </section>
  );
}
