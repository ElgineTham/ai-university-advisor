import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import type { CourseSummary } from "./types";

interface Props {
  courses: CourseSummary[] | null;
  failed: boolean;
  selected: string[];
  /** A course id of the major, shown as an example. */
  example?: string;
  onAdd: (id: string) => void;
  onRemove: (id: string) => void;
}

const MAX_OPTIONS = 8;

export default function CoursePicker({ courses, failed, selected, example = "CSE 121", onAdd, onRemove }: Props) {
  const uid = useId();
  const inputId = `${uid}-input`;
  const listId = `${uid}-list`;
  const errorId = `${uid}-error`;
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase().replace(/\s+/g, " ");
    if (!q || !courses) return [];
    return courses
      .filter(
        (c) =>
          !selected.includes(c.id) &&
          (c.id.toLowerCase().includes(q) || c.title.toLowerCase().includes(q)),
      )
      .slice(0, MAX_OPTIONS);
  }, [query, courses, selected]);

  const open = matches.length > 0;

  function clear() {
    setQuery("");
    setActive(-1);
  }

  // The open list closes first on Escape, wherever the focus is.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      // Not when it can't be seen, or under the switch question.
      if (inputRef.current?.closest("[hidden]") || document.querySelector('[aria-modal="true"]')) return;
      e.preventDefault();
      clear();
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [open]);

  function choose(id: string) {
    onAdd(id);
    clear();
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (open) setActive((a) => (a + 1) % matches.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (open) setActive((a) => (a <= 0 ? matches.length - 1 : a - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (open && active >= 0 && active < matches.length) choose(matches[active].id);
    } else if (e.key === "Escape" && query) {
      e.preventDefault();
      clear();
    }
  }

  return (
    <div className="picker">
      <label htmlFor={inputId}>Courses already taken</label>
      <input
        ref={inputRef}
        id={inputId}
        type="text"
        role="combobox"
        autoComplete="off"
        placeholder={`Search by number or title, e.g. ${example}`}
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-autocomplete="list"
        aria-activedescendant={open && active >= 0 ? `${uid}-opt-${active}` : undefined}
        aria-describedby={failed ? errorId : undefined}
        disabled={failed}
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setActive(-1);
        }}
        onKeyDown={onKeyDown}
      />
      {failed && (
        <p id={errorId} className="field-error">
          Couldn't load the course list. Is the API running?
        </p>
      )}
      {open && (
        <ul id={listId} role="listbox" aria-label="Matching courses" className="options">
          {matches.map((c, i) => (
            <li
              key={c.id}
              id={`${uid}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? "option active" : "option"}
              onMouseDown={(e) => e.preventDefault()}
              onMouseMove={() => setActive(i)}
              onClick={() => choose(c.id)}
            >
              {`${c.id} ${c.title}`}
            </li>
          ))}
        </ul>
      )}
      <ul aria-label="Selected courses" className="chips">
        {selected.map((id) => (
          <li key={id} className="chip">
            <span>{id}</span>
            <button type="button" aria-label={`Remove ${id}`} onClick={() => onRemove(id)}>
              <span aria-hidden="true">&times;</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
