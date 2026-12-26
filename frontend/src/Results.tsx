import type { Changes } from "./changes";
import { planToCsv } from "./csv";
import { slotName, termLabel } from "./labels";
import type { Area, Infeasible, Major, PickedSequence, Plan, PlanRequest } from "./types";

/** The look for a higher credit limit after a plan didn't fit. */
export type Search =
  | { status: "searching"; next: number }
  | { status: "found"; max: number; plan: Plan; sequences?: PickedSequence[] }
  | { status: "none" }
  | { status: "failed" };

/**
 * A first "doesn't fit" that isn't shown yet: "search" while the limit that works is looked for,
 * "waiting" after a change has stopped that and until the changed form is answered.
 */
export type Held = "search" | "waiting";

/** What the results side shows. `n` is the number of the request it answers. */
export type ResultState =
  | { kind: "idle" }
  | { kind: "loading" }
  /** `note` says that the plan uses a higher credit limit than the one asked for. */
  | { kind: "plan"; n: number; plan: Plan; sequences?: PickedSequence[]; changes: Changes | null; note?: string }
  | { kind: "infeasible"; n: number; data: Infeasible; body: PlanRequest; search: Search; held?: Held }
  | { kind: "error"; message: string };

/** The open class and the planned classes linked to it. */
export interface Selection {
  id: string;
  /** The details are in, so the links are known. */
  known: boolean;
  before: string[];
  after: string[];
}

interface Props {
  state: ResultState;
  major: Major;
  nameParts: (id: string) => { id: string; title?: string };
  selection: Selection | null;
  updating: boolean;
  /** A field is invalid, so the plan shown is the one from before. */
  invalid: boolean;
  /** The last update failed. */
  failure: string | null;
  /** The form is still the one that didn't fit. */
  current: boolean;
  canGraduateLater: boolean;
  onTryAgain: () => void;
  onUse: () => void;
  onGraduateLater: () => void;
  onOpenCourse: (id: string) => void;
}

const LOAD_SCALE = 20;

/** Equal gen-eds joined, in order of first appearance. */
function groupSlots(slots: string[], areas: Area[]): string[] {
  const counts = new Map<string, number>();
  for (const s of slots) counts.set(s, (counts.get(s) ?? 0) + 1);
  return [...counts].map(([s, n]) => (n > 1 ? `${slotName(s, areas)} ×${n}` : slotName(s, areas)));
}

function download(plan: Plan, areas: Area[]) {
  const blob = new Blob([planToCsv(plan, areas)], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "uw-course-plan.csv";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL?.(url), 1000);
}

type PlanViewProps = Pick<Props, "major" | "nameParts" | "selection" | "onOpenCourse"> & {
  state: Extract<ResultState, { kind: "plan" }>;
};

function Notes({ plan, sequences, major }: { plan: Plan; sequences?: PickedSequence[]; major: Major }) {
  const planned = new Set(plan.quarters.flatMap((q) => q.courses));
  const opens = plan.admission?.opens;
  const before: { key: string; text: string }[] = [];
  if (plan.ignored_completed.length > 0) {
    before.push({ key: "ignored", text: `Not in our course list, ignored: ${plan.ignored_completed.join(", ")}` });
  }
  if (major.draft) {
    before.push({
      key: "draft",
      text: `${major.short} plans are a draft. No ${major.short} adviser has checked them yet, so confirm yours with one.`,
    });
  }
  if (opens) {
    before.push({
      key: "admission",
      text: `This plan assumes you're admitted for ${termLabel(opens)}. That's the earliest possible, and it isn't guaranteed.`,
    });
  }
  if (major.foreign_language != null) {
    before.push({
      key: "language",
      text: `Your degree also needs a foreign language: up to ${major.foreign_language} credits, or none if you took enough in high school. This plan doesn't include it. You can use elective slots for it.`,
    });
  }
  for (const o of plan.overlaps ?? []) {
    before.push({
      key: `${o.course}|${o.with}`,
      text: planned.has(o.course)
        ? `${o.course} overlaps with ${o.with}. UW doesn't give full credit for both, so check with an adviser whether you need both.`
        : `${o.course} and ${o.with} overlap. UW doesn't give full credit for both, so we counted only one.`,
    });
  }
  // The id is the requirement's name in lower case.
  const more = (sequences ?? []).map((s) => ({
    key: s.id,
    text: `${s.id.charAt(0).toUpperCase()}${s.id.slice(1)} sequence: ${s.label}.`,
  }));
  if (plan.suggested && plan.suggested.length > 0) {
    more.push({
      key: "suggested",
      text: `These courses are suggestions, and others count too: ${plan.suggested.join(", ")}.`,
    });
  }
  return (
    <>
      {before.length > 0 && (
        <div className="notes">
          <h3>Before you rely on this plan</h3>
          {before.map((n) => (
            <p className="note" key={n.key}>
              {n.text}
            </p>
          ))}
        </div>
      )}
      {more.length > 0 && (
        <details className="notes more">
          <summary>More about this plan</summary>
          {more.map((n) => (
            <p className="note" key={n.key}>
              {n.text}
            </p>
          ))}
        </details>
      )}
    </>
  );
}

function PlanView({ state, major, nameParts, selection, onOpenCourse }: PlanViewProps) {
  const { plan, sequences, changes } = state;
  const n = plan.quarters.length;

  function course(c: string) {
    const { id, title } = nameParts(c);
    const change = changes?.marks.get(c);
    const links: string[] = [];
    if (selection?.before.includes(c)) links.push("Before");
    if (selection?.after.includes(c)) links.push("After");
    const self = selection?.id === c;
    const quiet = !!selection?.known && !self && links.length === 0;
    return (
      <li key={c}>
        <button
          type="button"
          className={quiet ? "course quiet" : "course"}
          data-course={c}
          aria-pressed={selection ? self : undefined}
          onClick={() => onOpenCourse(c)}
        >
          <span className="course-id">{id}</span>
          {title && (
            <>
              {" "}
              <span className="course-title">{title}</span>
            </>
          )}
          {change && (
            <>
              {" "}
              {/* Keyed by the answer, so that the mark of each update appears anew. */}
              <span key={state.n} className="mark changed">
                {change}
              </span>
            </>
          )}
          {links.map((word) => (
            <span key={word}>
              {" "}
              <span className="mark linked">{word}</span>
            </span>
          ))}
        </button>
      </li>
    );
  }

  return (
    <>
      <h2 tabIndex={-1} data-result-heading>
        Your plan
      </h2>
      {n === 0 ? (
        <>
          <p className="summary">You've already met every requirement. Nothing left to plan.</p>
          <Notes plan={plan} sequences={sequences} major={major} />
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
                    <td role="cell" className="classes">
                      {q.courses.length > 0 ? (
                        <ul className="course-list">{q.courses.map(course)}</ul>
                      ) : (
                        <span className="none">
                          {q.slots.length > 0 ? "Gen-eds and electives only" : "Nothing planned"}
                        </span>
                      )}
                    </td>
                    <td role="cell" className="gen-ed">
                      <ul className="slots">
                        {groupSlots(q.slots, major.areas).map((s) => (
                          <li key={s}>{s}</li>
                        ))}
                      </ul>
                    </td>
                    <td role="cell" className="credits">
                      <span>{q.credits}</span>
                      <span className="load" aria-hidden="true">
                        <span style={{ transform: `scaleX(${Math.min(1, q.credits / LOAD_SCALE)})` }} />
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Notes plan={plan} sequences={sequences} major={major} />
          <button type="button" className="secondary download" onClick={() => download(plan, major.areas)}>
            Download CSV
          </button>
        </>
      )}
    </>
  );
}

function NoFit(props: Pick<Props, "major" | "current" | "canGraduateLater" | "onUse" | "onGraduateLater"> & {
  state: Extract<ResultState, { kind: "infeasible" }>;
}) {
  const { state, major } = props;
  const { data, search } = state;
  // A changed form stops the search, so nothing is said about it.
  const shown = props.current ? search : null;
  return (
    <div className="alert no-fit">
      <div role="alert" key={state.n}>
        <h2 tabIndex={-1} data-result-heading>
          This plan doesn't fit
        </h2>
        {data.unscheduled.length > 0 && <p>{`Courses that didn't fit: ${data.unscheduled.join(", ")}`}</p>}
        {data.unscheduled_slots.length > 0 && (
          <p>{`Gen-ed and elective slots that didn't fit: ${groupSlots(data.unscheduled_slots, major.areas).join(", ")}`}</p>
        )}
      </div>
      <p role="status" className="search">
        {shown?.status === "searching" && "Checking higher credit limits…"}
        {shown?.status === "found" && `It fits with up to ${shown.max} credits per quarter.`}
        {shown?.status === "none" && "It doesn't fit with 20 credits per quarter either."}
        {shown?.status === "failed" && "Try more credits per quarter or a later graduation date."}
      </p>
      <div className="actions">
        {shown?.status === "found" && (
          <button type="button" className="primary" onClick={props.onUse}>
            {`Use ${shown.max} credits`}
          </button>
        )}
        {props.canGraduateLater && (
          <button type="button" className="secondary" onClick={props.onGraduateLater}>
            Graduate one quarter later
          </button>
        )}
      </div>
    </div>
  );
}

export default function Results(props: Props) {
  const { state } = props;
  const held = state.kind === "infeasible" ? state.held : undefined;
  let body;
  switch (state.kind) {
    case "idle":
      body = (
        <p className="empty">
          Choose your quarters and the courses you've finished, then build a plan. Your quarter-by-quarter schedule will
          appear here.
        </p>
      );
      break;
    case "loading":
      body = <p className="empty">Building your plan…</p>;
      break;
    case "plan":
      body = (
        <PlanView
          state={state}
          major={props.major}
          nameParts={props.nameParts}
          selection={props.selection}
          onOpenCourse={props.onOpenCourse}
        />
      );
      break;
    case "error":
      body = (
        <div role="alert" className="alert">
          <p>{state.message}</p>
        </div>
      );
      break;
    case "infeasible":
      if (!held) body = <NoFit {...props} state={state} />;
      // With an invalid field the line above says what to do instead.
      else if (held === "waiting" && !props.invalid) body = <p className="empty">Building your plan…</p>;
      break;
  }
  return (
    <section aria-label="Results" className="results">
      {/* The live regions stay in place, so that what appears in them is announced once. */}
      <div className="news">
        <p role="status" className="changes">
          {state.kind === "plan" && (state.note || state.changes) && (
            <span key={state.n}>{state.note ?? state.changes?.sentence}</span>
          )}
        </p>
        <p role="status" className="activity">
          {held === "search"
            ? "Checking higher credit limits…"
            : props.invalid
              ? "Fix the marked field to update the plan."
              : props.updating && !held
                ? "Updating…"
                : ""}
        </p>
      </div>
      {props.failure && (
        <div className="alert update-failed">
          <p role="alert">{props.failure}</p>
          <button type="button" className="secondary" onClick={props.onTryAgain}>
            Try again
          </button>
        </div>
      )}
      {body}
    </section>
  );
}
