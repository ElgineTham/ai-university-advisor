import { useEffect, useId, useRef } from "react";
import type { RefObject } from "react";
import { slotName, termName } from "./labels";
import type { Area, CourseDetail } from "./types";

interface Props {
  id: string;
  /** "BIOL 180 Introductory Biology", or the id alone. */
  name: string;
  /** Null until the details are in. */
  detail: CourseDetail | null;
  failed: boolean;
  areas: Area[];
  /** The linked classes that are in the plan, in plan order. */
  before: string[];
  after: string[];
  suggested: boolean;
  nameOf: (id: string) => string;
  /** The Plan section is showing. */
  active: boolean;
  panelRef: RefObject<HTMLElement>;
  onOpen: (id: string) => void;
  onClose: () => void;
}

function prereqText(groups: string[][]): string {
  if (groups.length === 0) return "None";
  return groups
    .map((g) => (g.length > 1 && groups.length > 1 ? `(${g.join(" or ")})` : g.join(" or ")))
    .join(" and ");
}

function Links(props: { title: string; ids: string[]; nameOf: (id: string) => string; onOpen: (id: string) => void }) {
  const uid = useId();
  return (
    <div className="links">
      <h4 id={uid}>{props.title}</h4>
      {props.ids.length === 0 ? (
        <p className="links-none">None</p>
      ) : (
        <ul aria-labelledby={uid}>
          {props.ids.map((id) => (
            <li key={id}>
              <button type="button" className="course-link" onClick={() => props.onOpen(id)}>
                {props.nameOf(id)}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A class's details beside the plan. The plan stays usable, so this isn't a dialog. */
export default function CourseDetails(props: Props) {
  const { id, detail, failed, areas, active, onClose } = props;
  const uid = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    closeRef.current?.focus({ preventScroll: true });
    if (props.panelRef.current) props.panelRef.current.scrollTop = 0;
  }, [id]);

  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      // The course search and the switch question use Escape themselves.
      if (e.key !== "Escape" || e.defaultPrevented || document.querySelector('[aria-modal="true"]')) return;
      onCloseRef.current();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [active]);

  return (
    <section ref={props.panelRef} className="details" aria-labelledby={`${uid}-name`}>
      <div className="details-head">
        <h3 id={`${uid}-name`}>{detail ? `${detail.id} ${detail.title}` : props.name}</h3>
        <button ref={closeRef} type="button" className="secondary" onClick={onClose}>
          Close
        </button>
      </div>
      {!detail && !failed && <p>Loading…</p>}
      {failed && <p role="alert">Couldn't load course details.</p>}
      {detail && (
        <>
          {props.suggested && <p className="suggestion">This is a suggestion. Other classes count too.</p>}
          <div className="facts">
            <p>{`${detail.credits} credits`}</p>
            <p>{`Offered: ${detail.offered.map(termName).join(", ")}`}</p>
            <p>{`Prerequisites: ${prereqText(detail.prereqs)}`}</p>
            {detail.recommended && detail.recommended.length > 0 && (
              <p>{`Recommended first: ${prereqText(detail.recommended)}`}</p>
            )}
            <p>
              {detail.unlocks.length > 0
                ? `Unlocks: ${detail.unlocks.join(", ")}`
                : "Unlocks: nothing in this course list"}
            </p>
            {detail.gen_ed.length > 0 && (
              <p>{`Counts toward: ${detail.gen_ed.map((code) => slotName(code, areas)).join(", ")}`}</p>
            )}
          </div>
          <Links title="Before this, in your plan" ids={props.before} nameOf={props.nameOf} onOpen={props.onOpen} />
          <Links title="After this, in your plan" ids={props.after} nameOf={props.nameOf} onOpen={props.onOpen} />
        </>
      )}
    </section>
  );
}
