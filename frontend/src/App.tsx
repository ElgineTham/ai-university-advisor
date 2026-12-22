import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent } from "react";
import { fetchCourses, fetchStartingPoints, requestPlan } from "./api";
import CourseDialog from "./CourseDialog";
import CoursePicker from "./CoursePicker";
import { AREA_CODES, QUARTER_CODES, slotName, termName } from "./labels";
import type { AreaCode } from "./labels";
import Results from "./Results";
import type { ResultState } from "./Results";
import type { CourseSummary, PlanRequest, StartingPoint } from "./types";

interface FormState {
  startQ: string;
  startY: string;
  gradQ: string;
  gradY: string;
  summer: boolean;
  maxCredits: string;
  total: string;
  areas: Record<AreaCode, string>;
  completed: string[];
  /** Chosen starting course per starting point id; empty if none are shown. */
  starting: Record<string, string>;
}

interface Errors {
  max?: string;
  total?: string;
  areas: Partial<Record<AreaCode, string>>;
}

const MAX_MSG = "Enter a whole number from 1 to 20.";
const RANGE_MSG = "Enter a whole number from 0 to 400.";
const SUM_MSG = "Credits earned elsewhere must be at least the sum of the per-area credits.";

function emptyAreas(): Record<AreaCode, string> {
  return { C: "", RSN: "", W: "", "A&H": "", SSc: "", NSc: "", AoI: "", DIV: "" };
}

function isWhole(s: string, min: number, max: number): boolean {
  if (s.trim() === "") return false;
  const n = Number(s);
  return Number.isInteger(n) && n >= min && n <= max;
}

/** Returns a request body, or the validation errors that stop it. */
function build(form: FormState): { body: PlanRequest } | { errors: Errors } {
  const errors: Errors = { areas: {} };
  let bad = false;

  if (!isWhole(form.maxCredits, 1, 20)) {
    errors.max = MAX_MSG;
    bad = true;
  }

  const totalFilled = form.total.trim() !== "";
  let totalOk = true;
  if (totalFilled && !isWhole(form.total, 0, 400)) {
    errors.total = RANGE_MSG;
    totalOk = false;
    bad = true;
  }
  let areasOk = true;
  let areaSum = 0;
  for (const code of AREA_CODES) {
    const v = form.areas[code];
    if (v.trim() === "") continue;
    if (!isWhole(v, 0, 400)) {
      errors.areas[code] = RANGE_MSG;
      areasOk = false;
      bad = true;
    } else {
      areaSum += Number(v);
    }
  }
  if (totalFilled && totalOk && areasOk && Number(form.total) < areaSum) {
    errors.total = SUM_MSG;
    bad = true;
  }
  if (bad) return { errors };

  const body: PlanRequest = {
    start: form.startQ + form.startY,
    graduate_by: form.gradQ + form.gradY,
    completed: form.completed,
    max_credits: Number(form.maxCredits),
    include_summer: form.summer || form.startQ === "SU" || form.gradQ === "SU",
  };
  const credits: Record<string, number> = {};
  if (totalFilled) credits.TOTAL = Number(form.total);
  for (const code of AREA_CODES) {
    if (form.areas[code].trim() !== "") credits[code] = Number(form.areas[code]);
  }
  if (Object.keys(credits).length > 0) body.completed_credits = credits;
  if (Object.keys(form.starting).length > 0) body.starting_points = { ...form.starting };
  return { body };
}

function nextQuarter(q: string, y: number, summer: boolean): { q: string; y: number } {
  switch (q) {
    case "AU":
      return { q: "WI", y: y + 1 };
    case "WI":
      return { q: "SP", y };
    case "SP":
      return summer ? { q: "SU", y } : { q: "AU", y };
    default:
      return { q: "AU", y };
  }
}

function QuarterYear(props: {
  legend: string;
  quarterLabel: string;
  yearLabel: string;
  quarter: string;
  year: string;
  years: number[];
  onQuarter: (v: string) => void;
  onYear: (v: string) => void;
}) {
  const uid = useId();
  return (
    <fieldset className="pair">
      <legend>{props.legend}</legend>
      <div className="pair-row">
      <label className="sr-only" htmlFor={`${uid}-q`}>
        {props.quarterLabel}
      </label>
      <select id={`${uid}-q`} value={props.quarter} onChange={(e) => props.onQuarter(e.target.value)}>
        {QUARTER_CODES.map((c) => (
          <option key={c} value={c}>
            {termName(c)}
          </option>
        ))}
      </select>
      <label className="sr-only" htmlFor={`${uid}-y`}>
        {props.yearLabel}
      </label>
      <select id={`${uid}-y`} value={props.year} onChange={(e) => props.onYear(e.target.value)}>
        {props.years.map((y) => (
          <option key={y} value={String(y)}>
            {y}
          </option>
        ))}
      </select>
      </div>
    </fieldset>
  );
}

export default function App() {
  const [thisYear] = useState(() => new Date().getFullYear());
  const years: number[] = [];
  for (let y = thisYear - 2; y <= thisYear + 8; y++) years.push(y);

  const [form, setForm] = useState<FormState>(() => ({
    startQ: "AU",
    startY: String(thisYear),
    gradQ: "SP",
    gradY: String(thisYear + 4),
    summer: false,
    maxCredits: "15",
    total: "",
    areas: emptyAreas(),
    completed: [],
    starting: {},
  }));
  const [startingPoints, setStartingPoints] = useState<StartingPoint[]>([]);
  const [errors, setErrors] = useState<Errors>({ areas: {} });
  const [advanced, setAdvanced] = useState(false);
  const [courses, setCourses] = useState<CourseSummary[] | null>(null);
  const [coursesFailed, setCoursesFailed] = useState(false);
  const [result, setResult] = useState<ResultState>({ kind: "idle" });
  const [open, setOpen] = useState<{ id: string; opener: HTMLElement } | null>(null);
  const inFlight = useRef(false);
  const resultsRef = useRef<HTMLDivElement>(null);
  const uid = useId();

  useEffect(() => {
    let cancelled = false;
    fetchCourses().then(
      (list) => {
        if (!cancelled) setCourses(list);
      },
      () => {
        if (!cancelled) setCoursesFailed(true);
      },
    );
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchStartingPoints().then(
      (list) => {
        if (cancelled) return;
        setStartingPoints(list);
        setForm((f) => ({ ...f, starting: Object.fromEntries(list.map((p) => [p.id, p.default])) }));
      },
      () => {
        /* Without the list the form has no starting question. */
      },
    );
    return () => {
      cancelled = true;
    };
  }, []);

  function patch(p: Partial<FormState>) {
    setForm((f) => ({ ...f, ...p }));
  }

  async function submit(f: FormState) {
    if (inFlight.current) return;
    const built = build(f);
    if ("errors" in built) {
      setErrors(built.errors);
      if (Object.keys(built.errors.areas).length > 0) setAdvanced(true);
      return;
    }
    setErrors({ areas: {} });
    inFlight.current = true;
    setResult({ kind: "loading" });
    try {
      const outcome = await requestPlan(built.body);
      setResult(outcome);
      resultsRef.current?.scrollIntoView?.({ block: "nearest" });
    } finally {
      inFlight.current = false;
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void submit(form);
  }

  const loading = result.kind === "loading";

  const maxNow = isWhole(form.maxCredits, 1, 20) ? Number(form.maxCredits) : null;
  const raiseTo = maxNow !== null && maxNow < 20 ? Math.min(20, maxNow + 3) : null;
  const gradNext = nextQuarter(form.gradQ, Number(form.gradY), form.summer);
  const canGraduateLater = gradNext.y >= years[0] && gradNext.y <= years[years.length - 1];

  function raise(to: number) {
    const next = { ...form, maxCredits: String(to) };
    setForm(next);
    void submit(next);
  }

  function graduateLater() {
    const next = { ...form, gradQ: gradNext.q, gradY: String(gradNext.y) };
    setForm(next);
    void submit(next);
  }

  const totalErr = errors.total;

  return (
    <div className="app">
      <header className="top">
        <h1>UW CS Course Planner</h1>
        <nav aria-label="Sections">
          <button type="button" className="tab" aria-current="page">
            Plan
          </button>
          <button type="button" className="tab" disabled>
            Chat (coming soon)
          </button>
        </nav>
      </header>

      <main className="layout">
        <form aria-label="Plan settings" className="settings" noValidate onSubmit={onSubmit}>
          <QuarterYear
            legend="Start"
            quarterLabel="Start quarter"
            yearLabel="Start year"
            quarter={form.startQ}
            year={form.startY}
            years={years}
            onQuarter={(v) => patch({ startQ: v })}
            onYear={(v) => patch({ startY: v })}
          />
          <QuarterYear
            legend="Graduate by"
            quarterLabel="Graduate by quarter"
            yearLabel="Graduate by year"
            quarter={form.gradQ}
            year={form.gradY}
            years={years}
            onQuarter={(v) => patch({ gradQ: v })}
            onYear={(v) => patch({ gradY: v })}
          />

          {startingPoints.map((point) => (
            <div className="field" key={point.id}>
              <label htmlFor={`${uid}-start-${point.id}`}>{point.question}</label>
              <select
                id={`${uid}-start-${point.id}`}
                value={form.starting[point.id] ?? point.default}
                aria-describedby={`${uid}-start-${point.id}-help`}
                onChange={(e) => patch({ starting: { ...form.starting, [point.id]: e.target.value } })}
              >
                {point.options.map((o) => (
                  <option key={o.course} value={o.course}>
                    {`${o.course}: ${o.label}`}
                  </option>
                ))}
              </select>
              <p id={`${uid}-start-${point.id}-help`} className="help">
                Courses you've already taken are skipped.
              </p>
            </div>
          ))}

          <div className="row">
            <div className="field">
              <label htmlFor={`${uid}-max`}>Max credits per quarter</label>
              <input
                id={`${uid}-max`}
                type="number"
                inputMode="numeric"
                value={form.maxCredits}
                aria-invalid={errors.max ? true : undefined}
                aria-describedby={errors.max ? `${uid}-max-err` : undefined}
                onChange={(e) => patch({ maxCredits: e.target.value })}
              />
              {errors.max && (
                <p id={`${uid}-max-err`} className="field-error">
                  {errors.max}
                </p>
              )}
            </div>
            <label className="check">
              <input type="checkbox" checked={form.summer} onChange={(e) => patch({ summer: e.target.checked })} />
              Include summer quarters
            </label>
          </div>

          <CoursePicker
            courses={courses}
            failed={coursesFailed}
            selected={form.completed}
            onAdd={(id) => setForm((f) => (f.completed.includes(id) ? f : { ...f, completed: [...f.completed, id] }))}
            onRemove={(id) => setForm((f) => ({ ...f, completed: f.completed.filter((c) => c !== id) }))}
          />

          <div className="field">
            <label htmlFor={`${uid}-total`}>Credits already earned elsewhere</label>
            <input
              id={`${uid}-total`}
              type="number"
              inputMode="numeric"
              value={form.total}
              aria-invalid={totalErr ? true : undefined}
              aria-describedby={`${uid}-total-help${totalErr ? ` ${uid}-total-err` : ""}`}
              onChange={(e) => patch({ total: e.target.value })}
            />
            {totalErr && (
              <p id={`${uid}-total-err`} className="field-error">
                {totalErr}
              </p>
            )}
            <p id={`${uid}-total-help`} className="help">
              Covers AP, transfer and other college credit outside this course list. Open Advanced to say which gen-ed
              areas that credit covered.
            </p>
            <button
              type="button"
              className="link"
              aria-expanded={advanced}
              aria-controls={`${uid}-areas`}
              onClick={() => setAdvanced((a) => !a)}
            >
              Advanced
            </button>
            {advanced && (
              <div id={`${uid}-areas`} className="areas">
                {AREA_CODES.map((code) => {
                  const err = errors.areas[code];
                  return (
                    <div className="area" key={code}>
                      <label htmlFor={`${uid}-area-${code}`}>{slotName(code)}</label>
                      <input
                        id={`${uid}-area-${code}`}
                        type="number"
                        inputMode="numeric"
                        value={form.areas[code]}
                        aria-invalid={err ? true : undefined}
                        aria-describedby={err ? `${uid}-area-${code}-err` : undefined}
                        onChange={(e) => patch({ areas: { ...form.areas, [code]: e.target.value } })}
                      />
                      {err && (
                        <p id={`${uid}-area-${code}-err`} className="field-error">
                          {err}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <button type="submit" className="primary" disabled={loading}>
            Build plan
          </button>
        </form>

        <div ref={resultsRef} className="results-col">
          <Results
            state={result}
            raiseTo={raiseTo}
            canGraduateLater={canGraduateLater}
            onRaise={raise}
            onGraduateLater={graduateLater}
            onOpenCourse={(id, opener) => setOpen({ id, opener })}
          />
        </div>
      </main>

      {open && <CourseDialog id={open.id} opener={open.opener} onClose={() => setOpen(null)} />}
    </div>
  );
}
