import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, ReactNode } from "react";
import { fetchCourse, fetchCourses, requestPlan } from "./api";
import { compare } from "./changes";
import CourseDetails from "./CourseDialog";
import CoursePicker from "./CoursePicker";
import { AREA_CODES, QUARTER_CODES, slotName, termName } from "./labels";
import type { AreaCode } from "./labels";
import Results from "./Results";
import type { ResultState, Selection } from "./Results";
import type { CourseDetail, CourseSummary, Major, PickedSequence, Plan, PlanRequest } from "./types";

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
  /** Chosen starting course per starting point id; empty if the major has none. */
  starting: Record<string, string>;
  /** Selected choice per sequence id; none for "Choose for me". */
  sequences: Record<string, string>;
  /** Chosen admission path; empty if the major doesn't ask. */
  admission: string;
}

interface Errors {
  total?: string;
  areas: Partial<Record<AreaCode, string>>;
}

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
function build(form: FormState, major: string): { body: PlanRequest } | { errors: Errors } {
  const errors: Errors = { areas: {} };
  let bad = false;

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
    major,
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
  if (Object.keys(form.sequences).length > 0) body.sequences = { ...form.sequences };
  if (form.admission) body.admission = form.admission;
  return { body };
}

/** The errors shown before, without those of fields that have become valid. */
function stillWrong(shown: Errors, now: Errors): Errors {
  const left: Errors = { areas: {} };
  if (shown.total) left.total = now.total;
  for (const code of AREA_CODES) {
    if (shown.areas[code] && now.areas[code]) left.areas[code] = now.areas[code];
  }
  return left;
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

/** Wait after the last change before the plan is asked for again. */
const UPDATE_DELAY = 400;
/** A shorter wait than this isn't worth a word. */
const SLOW = 300;
/** An option longer than this may be cut off in its select. */
const LONG_OPTION = 32;
const MAX_CREDITS = 20;

type GroupId = "when" | "done" | "start";

function FullLabel({ text }: { text: string | undefined }) {
  return text && text.length > LONG_OPTION ? <p className="help full-label">{text}</p> : null;
}

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** One group of settings: open with its fields, or closed with a line about their values. */
function Group(props: {
  id: string;
  name: string;
  open: boolean;
  summary: string;
  /** A field in the group is invalid: closed, it says so instead of its summary. */
  invalid?: boolean;
  headingRef: (button: HTMLButtonElement | null) => void;
  onToggle: () => void;
  next?: { name: string; go: () => void };
  children: ReactNode;
}) {
  const { id, open } = props;
  return (
    <div className="group">
      <div className="group-head">
        <h3>
          <button
            ref={props.headingRef}
            type="button"
            aria-expanded={open}
            aria-controls={`${id}-fields`}
            aria-describedby={open ? undefined : `${id}-summary`}
            onClick={props.onToggle}
          >
            {props.name}
          </button>
        </h3>
        {!open && (
          <p id={`${id}-summary`} className={props.invalid ? "field-error" : "group-summary"}>
            {props.invalid ? "Needs a fix" : props.summary}
          </p>
        )}
      </div>
      <div id={`${id}-fields`} className="group-fields" hidden={!open}>
        {props.children}
        {props.next && (
          <button type="button" className="secondary next" onClick={props.next.go}>
            {`Next: ${props.next.name}`}
          </button>
        )}
      </div>
    </div>
  );
}

interface Props {
  hidden: boolean;
  major: Major;
  /** Called once there is something that switching majors would clear. */
  onUsed: () => void;
  /** The question about switching majors is open: a waiting update is held back. */
  paused: boolean;
}

export default function Planner({ hidden, major, onUsed, paused }: Props) {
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
    starting: Object.fromEntries(major.starting_points.map((p) => [p.id, p.default])),
    admission: major.admission?.default ?? "",
    sequences: {},
  }));
  /** What stopped the last Build plan, until its field is valid. After the first answer the form is checked as it is. */
  const [submitErrors, setSubmitErrors] = useState<Errors>({ areas: {} });
  const [advanced, setAdvanced] = useState(false);
  const [group, setGroup] = useState<GroupId | null>("when");
  const [courses, setCourses] = useState<CourseSummary[] | null>(null);
  const [coursesFailed, setCoursesFailed] = useState(false);
  const [result, setResult] = useState<ResultState>({ kind: "idle" });
  /** A plan or "doesn't fit" has come in: from now on the plan follows the form. */
  const [answered, setAnswered] = useState(false);
  /** The number of the request being waited for. */
  const [pending, setPending] = useState<number | null>(null);
  const [slow, setSlow] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [details, setDetails] = useState<Record<string, CourseDetail>>({});
  const [detailFailed, setDetailFailed] = useState<string | null>(null);

  /** Only the answer to the newest request counts. */
  const newest = useRef(0);
  const lastSent = useRef<string | null>(null);
  const waiting = useRef(false);
  const answeredRef = useRef(false);
  const lastPlan = useRef<Plan | null>(null);
  /** Nothing has changed since the first plan was asked for, so it may be shown without a click. */
  const untouched = useRef(false);
  /** A student who has set the limit keeps it: a higher one is then only offered. */
  const sliderMoved = useRef(false);
  const alive = useRef(true);
  /** The last element of the results or the details that had the focus. */
  const focused = useRef<Element | null>(null);
  /** Set by a button that asks for an answer, which then gets the focus. */
  const follow = useRef<Element | null>(null);
  /** Set when the first invalid field should get the focus. */
  const toInvalid = useRef(false);
  /** Set when the first answer should be brought into view. */
  const reveal = useRef(false);
  const formRef = useRef<HTMLFormElement>(null);
  const resultsRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const headings = useRef<Partial<Record<GroupId, HTMLButtonElement | null>>>({});
  const uid = useId();

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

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

  const built = build(form, major.id);
  const body = "body" in built ? built.body : null;
  const key = body && JSON.stringify(body);
  const errors = answered ? ("errors" in built ? built.errors : { areas: {} }) : submitErrors;
  const held = result.kind === "infeasible" ? result.held : undefined;
  /** An answer is on the screen. */
  const revealed = answered && !held;

  function showInvalid(found: Errors) {
    setGroup("done");
    if (Object.keys(found.areas).length > 0) setAdvanced(true);
  }

  /** Every change the student makes to the form goes through here. */
  function change(update: (f: FormState) => FormState) {
    onUsed();
    untouched.current = false;
    const next = update(form);
    setForm(next);
    const check = build(next, major.id);
    setSubmitErrors((shown) => stillWrong(shown, "errors" in check ? check.errors : { areas: {} }));
    if (answeredRef.current && "errors" in check) {
      // Only a field that was fine before opens its group, so the student can stay elsewhere.
      const before: Errors = "errors" in built ? built.errors : { areas: {} };
      const added: Errors = { areas: {} };
      if (!before.total) added.total = check.errors.total;
      for (const code of AREA_CODES) {
        if (!before.areas[code] && check.errors.areas[code]) added.areas[code] = check.errors.areas[code];
      }
      if (added.total || Object.keys(added.areas).length > 0) showInvalid(added);
    }
    if (result.kind === "infeasible" && result.held) {
      // A change stops the search for the first plan. The same request as before changes nothing.
      const same = "body" in check && JSON.stringify(check.body) === lastSent.current && !waiting.current;
      // Changed or invalid, the old answer isn't shown.
      const held = !same ? "waiting" : result.held === "search" ? "search" : undefined;
      if (held !== result.held) setResult({ ...result, held });
    }
  }

  function patch(p: Partial<FormState>) {
    change((f) => ({ ...f, ...p }));
  }

  /** The results' own heading, else the Plan section's. */
  function focusResults() {
    const heading =
      resultsRef.current?.querySelector<HTMLElement>("[data-result-heading]") ??
      formRef.current?.querySelector<HTMLElement>("[data-plan-heading]");
    heading?.focus({ preventScroll: true });
  }

  /** Closes the details of a class that the new answer doesn't show. */
  function keepOpen(planned: Set<string>) {
    if (openId !== null && !planned.has(openId)) setOpenId(null);
  }

  // Answers arrive long after the render that asked, so the newest keepOpen is used.
  const keepOpenRef = useRef(keepOpen);
  keepOpenRef.current = keepOpen;

  function showPlan(plan: Plan, sequences: PickedSequence[] | undefined, n: number, note?: string) {
    const changes = lastPlan.current ? compare(lastPlan.current, plan) : null;
    lastPlan.current = plan;
    keepOpenRef.current(new Set(plan.quarters.flatMap((q) => q.courses)));
    setResult({ kind: "plan", n, plan, sequences, changes, note });
  }

  async function send(request: PlanRequest) {
    const n = ++newest.current;
    // A first try starts afresh; one sent while it is unanswered belongs to it.
    if (!answeredRef.current && !waiting.current) untouched.current = !sliderMoved.current;
    lastSent.current = JSON.stringify(request);
    waiting.current = true;
    onUsed();
    setPending(n);
    setFailure(null);
    if (!answeredRef.current) setResult({ kind: "loading" });
    const outcome = await requestPlan(request);
    if (!alive.current || n !== newest.current) return;
    waiting.current = false;
    setPending(null);
    if (outcome.kind === "error") {
      if (answeredRef.current) {
        setFailure(outcome.message);
        setResult((r) => (r.kind === "infeasible" && r.held ? { ...r, held: undefined } : r));
      } else setResult(outcome);
      return;
    }
    const first = !answeredRef.current;
    if (first) {
      answeredRef.current = true;
      setAnswered(true);
      reveal.current = true;
    }
    if (outcome.kind === "plan") {
      showPlan(outcome.plan, outcome.sequences, n);
    } else {
      keepOpenRef.current(new Set());
      setResult({
        kind: "infeasible",
        n,
        data: outcome.data,
        body: request,
        held: first && untouched.current && request.max_credits < MAX_CREDITS ? "search" : undefined,
        search:
          request.max_credits < MAX_CREDITS
            ? { status: "searching", next: request.max_credits + 1 }
            : { status: "none" },
      });
    }
  }

  /** Sends the form at once. `again` sends it even if it was the last thing sent. */
  function submit(f: FormState, again = false) {
    const check = build(f, major.id);
    if ("errors" in check) {
      setSubmitErrors(check.errors);
      // After the first answer the change that broke the field has opened its group.
      if (!answeredRef.current) showInvalid(check.errors);
      return;
    }
    setSubmitErrors({ areas: {} });
    const same = JSON.stringify(check.body) === lastSent.current;
    if (same && !again && (answeredRef.current || waiting.current)) return;
    void send(check.body);
  }

  // After the first answer the plan follows the form. Leaving the section cancels the wait.
  useEffect(() => {
    if (!answered || hidden || paused || !body || key === lastSent.current) return;
    const timer = setTimeout(() => {
      if (key !== lastSent.current) void send(body);
    }, UPDATE_DELAY);
    return () => clearTimeout(timer);
  }, [key, answered, hidden, paused]);

  useEffect(() => {
    if (pending === null) {
      setSlow(false);
      return;
    }
    const timer = setTimeout(() => setSlow(true), SLOW);
    return () => clearTimeout(timer);
  }, [pending === null]);

  // One credit limit higher at a time, while the form is still the one that didn't fit.
  const current = result.kind === "infeasible" && key === JSON.stringify(result.body);
  const searching = current && pending === null;
  useEffect(() => {
    if (!searching || result.kind !== "infeasible" || result.search.status !== "searching") return;
    const max = result.search.next;
    let cancelled = false;
    void requestPlan({ ...result.body, max_credits: max }).then((outcome) => {
      if (cancelled) return;
      if (outcome.kind === "plan" && result.held === "search") {
        // The first plan is shown right away, with the limit it needed.
        const note = `${result.body.max_credits} credits per quarter doesn't fit, so this plan uses up to ${max}.`;
        lastSent.current = JSON.stringify({ ...result.body, max_credits: max });
        setForm((f) => ({ ...f, maxCredits: String(max) }));
        showPlan(outcome.plan, outcome.sequences, ++newest.current, note);
        return;
      }
      const more = outcome.kind === "infeasible" && max < MAX_CREDITS;
      setResult({
        ...result,
        search:
          outcome.kind === "plan"
            ? { status: "found", max, plan: outcome.plan, sequences: outcome.sequences }
            : outcome.kind === "error"
              ? { status: "failed" }
              : more
                ? { status: "searching", next: max + 1 }
                : { status: "none" },
        // The end of the search shows what it found: nothing.
        held: more ? result.held : undefined,
      });
    });
    return () => {
      cancelled = true;
    };
  }, [result, searching]);

  // With the first answer on the screen, the groups close and it comes into view.
  useLayoutEffect(() => {
    if (!revealed || !reveal.current) return;
    reveal.current = false;
    const active = document.activeElement;
    // Build plan and the fields of a group are about to disappear.
    const lost = active === document.body || !!active?.closest(".group-fields, .build");
    if (!("errors" in build(form, major.id))) setGroup(null);
    if (lost && !hidden) focusResults();
  }, [revealed]);

  // The focus never falls back to the page.
  useLayoutEffect(() => {
    if (toInvalid.current) {
      toInvalid.current = false;
      formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
    }
    if (hidden) {
      // Coming back to the section, the focus goes where the way back puts it.
      follow.current = null;
      return;
    }
    const active = document.activeElement;
    const nowhere = active === null || active === document.body;
    if (active?.matches(".build:disabled")) {
      // A disabled button loses the focus, which waits on the section's heading for the answer.
      follow.current = active;
      formRef.current?.querySelector<HTMLElement>("[data-plan-heading]")?.focus({ preventScroll: true });
    } else if (follow.current && pending === null && !held) {
      const from = follow.current;
      // Unless the student has gone on to something else in the meantime.
      if (nowhere || active === from || active?.matches("[data-result-heading], [data-plan-heading]")) {
        // Build plan is still there after a failed first try.
        if (from.isConnected && from.matches(".build")) (from as HTMLElement).focus({ preventScroll: true });
        else focusResults();
      }
      follow.current = null;
    } else if (nowhere && focused.current && !focused.current.isConnected) {
      focusResults();
    }
  });

  // On a narrow screen the settings can push the first answer, and the first plan, below the window.
  // Scroll only as far as it takes to show the first quarter.
  const shown = result.kind === "plan" || (result.kind === "infeasible" && !held) ? result.kind : null;
  const seen = useRef<Set<string>>(new Set());
  useEffect(() => {
    if (!shown || hidden || seen.current.has(shown)) return;
    seen.current.add(shown);
    const find = (selector: string) => resultsRef.current?.querySelector(selector);
    (find(".plan tbody tr") ?? find(".no-fit") ?? find(".summary"))?.scrollIntoView?.({ block: "nearest" });
  }, [shown]);

  useEffect(() => {
    if (openId === null || details[openId]) return;
    let cancelled = false;
    fetchCourse(openId).then(
      (d) => {
        if (!cancelled) setDetails((all) => ({ ...all, [openId]: d }));
      },
      () => {
        if (!cancelled) setDetailFailed(openId);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [openId]);

  function planButton(id: string): HTMLElement | null {
    return resultsRef.current?.querySelector<HTMLElement>(`[data-course="${id}"]`) ?? null;
  }

  // The open class stays in view beside the details, or above them on a phone.
  useEffect(() => {
    if (openId !== null) planButton(openId)?.scrollIntoView?.({ block: "nearest" });
  }, [openId]);

  function openCourse(id: string) {
    setDetailFailed(null);
    setOpenId(id);
  }

  function closeCourse() {
    const button = openId === null ? null : planButton(openId);
    setOpenId(null);
    if (button) button.focus();
    else focusResults();
  }

  function toggleCourse(id: string) {
    if (openId === id) closeCourse();
    else openCourse(id);
  }

  const titles = new Map(courses?.map((c) => [c.id, c.title]));
  const nameParts = (id: string) => ({ id, title: titles.get(id) });
  const nameOf = (id: string) => (titles.has(id) ? `${id} ${titles.get(id)}` : id);

  // The links of the open class, among the classes of the plan and in its order.
  let selection: Selection | null = null;
  const plan = result.kind === "plan" ? result.plan : null;
  const detail = openId === null ? null : (details[openId] ?? null);
  if (openId !== null && plan) {
    const quarter = new Map(plan.quarters.flatMap((q, i) => q.courses.map((c): [string, number] => [c, i])));
    const planned = [...quarter.keys()];
    const own = quarter.get(openId) ?? NaN;
    const first = new Set([...(detail?.prereqs ?? []), ...(detail?.recommended ?? [])].flat());
    const unlocks = new Set(detail?.unlocks);
    selection = {
      id: openId,
      known: detail !== null,
      // Only in the right direction: a named class the plan has later isn't "before".
      before: planned.filter((c) => first.has(c) && quarter.get(c)! < own),
      after: planned.filter((c) => unlocks.has(c) && quarter.get(c)! > own),
    };
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    submit(form);
  }

  /** Enter in a field sends at once, with or without the Build plan button. */
  function onKeyDown(e: KeyboardEvent<HTMLFormElement>) {
    if (e.key !== "Enter" || e.defaultPrevented) return;
    if (!(e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement)) return;
    e.preventDefault();
    submit(form);
  }

  /** An empty choice is "Choose for me", which isn't sent. */
  function pickSequence(id: string, choice: string) {
    change((f) => {
      const sequences = { ...f.sequences };
      if (!choice) delete sequences[id];
      else sequences[id] = choice;
      return { ...f, sequences };
    });
  }

  const gradNext = nextQuarter(form.gradQ, Number(form.gradY), form.summer);
  const canGraduateLater = gradNext.y >= years[0] && gradNext.y <= years[years.length - 1];

  /** With an invalid field a button of the results does nothing but show it. */
  function blocked(): boolean {
    if (!("errors" in built)) return false;
    setSubmitErrors({ ...built.errors });
    showInvalid(built.errors);
    toInvalid.current = true;
    return true;
  }

  function graduateLater() {
    if (blocked()) return;
    const next = { ...form, gradQ: gradNext.q, gradY: String(gradNext.y) };
    onUsed();
    setForm(next);
    follow.current = document.activeElement;
    submit(next);
  }

  function tryAgain() {
    if (blocked()) return;
    follow.current = document.activeElement;
    submit(form, true);
  }

  /** Shows the plan the search found, which needs no new request. */
  function useFound() {
    if (result.kind !== "infeasible" || result.search.status !== "found") return;
    const { max, plan: found, sequences } = result.search;
    const n = ++newest.current;
    waiting.current = false;
    setPending(null);
    setFailure(null);
    lastSent.current = JSON.stringify({ ...result.body, max_credits: max });
    onUsed();
    setForm({ ...form, maxCredits: String(max) });
    follow.current = document.activeElement;
    showPlan(found, sequences, n);
  }

  const groups: { id: GroupId; name: string }[] = [
    { id: "when", name: "When" },
    { id: "done", name: "What you've finished" },
    ...(major.starting_points.length > 0 || (major.sequences ?? []).length > 0
      ? [{ id: "start" as const, name: "Where you start" }]
      : []),
  ];

  function summary(id: GroupId): string {
    if (id === "when") {
      const when = `${termName(form.startQ)} ${form.startY} to ${termName(form.gradQ)} ${form.gradY}`;
      const label = major.admission?.options.find((o) => o.id === form.admission)?.label;
      if (!label) return when;
      // "I" and "I'm" keep their capital; other labels continue the sentence in lower case.
      const admitted = /^I(['’]m)?\b/.test(label) ? label : `${label.charAt(0).toLowerCase()}${label.slice(1)}`;
      return `${when}. Admitted: ${admitted}`;
    }
    if (id === "done") {
      // The total, or what the areas add up to when only they are filled.
      const credits =
        form.total.trim() !== "" ? Number(form.total) : AREA_CODES.reduce((sum, c) => sum + Number(form.areas[c]), 0);
      const parts = [];
      if (form.completed.length > 0) parts.push(count(form.completed.length, "class", "classes"));
      if (credits > 0) parts.push(count(credits, "other credit", "other credits"));
      return parts.join(", ") || "Nothing yet";
    }
    return [
      ...major.starting_points.map((p) => form.starting[p.id] ?? p.default),
      ...(major.sequences ?? []).flatMap((s) => s.choices.find((c) => c.id === form.sequences[s.id])?.label ?? []),
    ].join("; ");
  }

  function groupProps(id: GroupId) {
    const at = groups.findIndex((g) => g.id === id);
    const next = groups[at + 1];
    return {
      id: `${uid}-${id}`,
      name: groups[at].name,
      open: group === id,
      summary: summary(id),
      // Only this group has fields that are checked.
      invalid: id === "done" && (!!errors.total || Object.keys(errors.areas).length > 0),
      headingRef: (button: HTMLButtonElement | null) => {
        headings.current[id] = button;
      },
      onToggle: () => setGroup((g) => (g === id ? null : id)),
      next: next && {
        name: next.name,
        go: () => {
          setGroup(next.id);
          headings.current[next.id]?.focus();
        },
      },
    };
  }

  const totalErr = errors.total;

  return (
    <div className="layout" hidden={hidden}>
      <form
        ref={formRef}
        aria-label="Plan settings"
        className="settings"
        noValidate
        onSubmit={onSubmit}
        onKeyDown={onKeyDown}
        onFocus={() => (focused.current = null)}
      >
        <h2 tabIndex={-1} data-plan-heading>
          Plan your quarters
        </h2>

        <div className="groups">
          <Group {...groupProps("when")}>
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

            {major.admission && (
              <div className="field">
                <label htmlFor={`${uid}-admission`}>{major.admission.question}</label>
                <select
                  id={`${uid}-admission`}
                  value={form.admission}
                  onChange={(e) => patch({ admission: e.target.value })}
                >
                  {major.admission.options.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.label}
                    </option>
                  ))}
                </select>
                <FullLabel text={major.admission.options.find((o) => o.id === form.admission)?.label} />
              </div>
            )}
          </Group>

          <Group {...groupProps("done")}>
            <CoursePicker
              courses={courses}
              failed={coursesFailed}
              selected={form.completed}
              example={major.starting_points[0]?.default}
              onAdd={(id) => change((f) => (f.completed.includes(id) ? f : { ...f, completed: [...f.completed, id] }))}
              onRemove={(id) => change((f) => ({ ...f, completed: f.completed.filter((c) => c !== id) }))}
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
              <div className="advanced-head">
                <button
                  type="button"
                  className="link"
                  aria-expanded={advanced}
                  aria-controls={`${uid}-areas`}
                  onClick={() => setAdvanced((a) => !a)}
                >
                  Advanced
                </button>
                {!advanced && Object.keys(errors.areas).length > 0 && <p className="field-error">Needs a fix</p>}
              </div>
              {advanced && (
                <div id={`${uid}-areas`} className="areas">
                  {AREA_CODES.filter((code) => major.areas.some((a) => a.code === code)).map((code) => {
                    const err = errors.areas[code];
                    return (
                      <div className="area" key={code}>
                        <label htmlFor={`${uid}-area-${code}`}>{slotName(code, major.areas)}</label>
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
          </Group>

          {groups.some((g) => g.id === "start") && (
            <Group {...groupProps("start")}>
              {major.starting_points.map((point) => {
                const value = form.starting[point.id] ?? point.default;
                const option = point.options.find((o) => o.course === value);
                return (
                  <div className="field" key={point.id}>
                    <label htmlFor={`${uid}-start-${point.id}`}>{point.question}</label>
                    <select
                      id={`${uid}-start-${point.id}`}
                      value={value}
                      aria-describedby={`${uid}-start-${point.id}-help`}
                      onChange={(e) => patch({ starting: { ...form.starting, [point.id]: e.target.value } })}
                    >
                      {point.options.map((o) => (
                        <option key={o.course} value={o.course}>
                          {`${o.course}: ${o.label}`}
                        </option>
                      ))}
                    </select>
                    <FullLabel text={option && `${option.course}: ${option.label}`} />
                    <p id={`${uid}-start-${point.id}-help`} className="help">
                      Courses you've already taken are skipped.
                    </p>
                  </div>
                );
              })}

              {(major.sequences ?? []).map((sequence) => {
                const value = form.sequences[sequence.id] ?? "";
                const id = `${uid}-sequence-${sequence.id}`;
                return (
                  <div className="field" key={sequence.id}>
                    <label htmlFor={id}>{sequence.question}</label>
                    <select
                      id={id}
                      value={value}
                      aria-describedby={value ? undefined : `${id}-help`}
                      onChange={(e) => pickSequence(sequence.id, e.target.value)}
                    >
                      <option value="">Choose for me</option>
                      {sequence.choices.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.label}
                        </option>
                      ))}
                    </select>
                    <FullLabel text={sequence.choices.find((c) => c.id === value)?.label} />
                    {!value && (
                      <p id={`${id}-help`} className="help">
                        The plan continues a sequence you've already started, or uses the first one in this list.
                      </p>
                    )}
                  </div>
                );
              })}
            </Group>
          )}
        </div>

        <div className="field load-field">
          <div className="slider-head">
            <label htmlFor={`${uid}-max`}>Credits per quarter</label>
            <output htmlFor={`${uid}-max`} aria-hidden="true">{`Up to ${form.maxCredits}`}</output>
          </div>
          <input
            id={`${uid}-max`}
            type="range"
            min={1}
            max={MAX_CREDITS}
            step={1}
            value={form.maxCredits}
            aria-valuetext={`Up to ${count(Number(form.maxCredits), "credit", "credits")}`}
            onChange={(e) => {
              sliderMoved.current = true;
              patch({ maxCredits: e.target.value });
            }}
          />
        </div>
        <label className="check">
          <input type="checkbox" checked={form.summer} onChange={(e) => patch({ summer: e.target.checked })} />
          Include summer quarters
        </label>

        {revealed ? (
          <p className="live-note">The plan updates as you change things.</p>
        ) : (
          <button type="submit" className="primary build" disabled={result.kind === "loading" || !!held}>
            Build plan
          </button>
        )}
      </form>

      <div
        className={openId === null ? "plan-area" : "plan-area with-details"}
        onFocus={(e) => (focused.current = e.target)}
      >
        <div ref={resultsRef} className="results-col">
          <Results
            state={result}
            major={major}
            nameParts={nameParts}
            selection={selection}
            updating={slow && pending !== null && answered}
            invalid={answered && "errors" in built}
            failure={failure}
            current={current}
            canGraduateLater={canGraduateLater}
            onTryAgain={tryAgain}
            onUse={useFound}
            onGraduateLater={graduateLater}
            onOpenCourse={toggleCourse}
          />
        </div>
        {openId !== null && (
          <CourseDetails
            id={openId}
            name={nameOf(openId)}
            detail={detail}
            failed={detailFailed === openId}
            areas={major.areas}
            before={selection?.before ?? []}
            after={selection?.after ?? []}
            suggested={plan?.suggested?.includes(openId) ?? false}
            nameOf={nameOf}
            active={!hidden}
            panelRef={panelRef}
            onOpen={openCourse}
            onClose={closeCourse}
          />
        )}
      </div>
    </div>
  );
}
