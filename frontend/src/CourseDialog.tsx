import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { fetchCourse } from "./api";
import { slotName, termName } from "./labels";
import type { Area, CourseDetail } from "./types";

interface Props {
  id: string;
  areas: Area[];
  opener: HTMLElement | null;
  onClose: () => void;
}

function prereqText(groups: string[][]): string {
  if (groups.length === 0) return "None";
  return groups
    .map((g) => (g.length > 1 && groups.length > 1 ? `(${g.join(" or ")})` : g.join(" or ")))
    .join(" and ");
}

export default function CourseDialog({ id, areas, opener, onClose }: Props) {
  const [detail, setDetail] = useState<CourseDetail | null>(null);
  const [failed, setFailed] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    let cancelled = false;
    fetchCourse(id).then(
      (d) => {
        if (!cancelled) setDetail(d);
      },
      () => {
        if (!cancelled) setFailed(true);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [id]);

  useEffect(() => {
    closeRef.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") onCloseRef.current();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      opener?.focus();
    };
  }, [opener]);

  function trapTab(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key !== "Tab" || !panelRef.current) return;
    const items = panelRef.current.querySelectorAll<HTMLElement>("button:not([disabled]), [href]");
    if (items.length === 0) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  const titleId = `course-dialog-title-${id.replace(/\s+/g, "-")}`;

  return (
    <div
      className="backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onKeyDown={trapTab}
      >
        <h2 id={titleId}>{detail ? `${detail.id} ${detail.title}` : id}</h2>
        {!detail && !failed && <p>Loading…</p>}
        {failed && <p>Couldn't load course details.</p>}
        {detail && (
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
        )}
        <button ref={closeRef} type="button" className="secondary" onClick={onClose}>
          Close
        </button>
      </div>
    </div>
  );
}
