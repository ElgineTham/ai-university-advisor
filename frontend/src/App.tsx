import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { fetchMajors } from "./api";
import Chat from "./Chat";
import Planner from "./Planner";
import SwitchDialog from "./SwitchDialog";
import type { Major } from "./types";

const TABS = [
  { id: "chat", label: "Chat" },
  { id: "plan", label: "Plan" },
] as const;

type TabId = (typeof TABS)[number]["id"];

export default function App() {
  const [majors, setMajors] = useState<Major[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [wanted, setWanted] = useState(() => new URLSearchParams(window.location.search).get("major"));
  /** The major waiting for the student to confirm the switch. */
  const [pending, setPending] = useState<Major | null>(null);
  const [tab, setTab] = useState<TabId>("chat");
  const chatScroll = useRef(0);
  const pendingScroll = useRef<number | null>(null);
  /** Whether switching majors would clear anything. */
  const used = useRef(false);
  /** Set when a button of the first screen made the choice; the button is gone afterwards. */
  const focusSelect = useRef(false);
  const selectRef = useRef<HTMLSelectElement>(null);
  const uid = useId();

  const major = majors?.find((m) => m.id === wanted) ?? (majors?.length === 1 ? majors[0] : undefined);

  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    fetchMajors().then(
      (list) => {
        if (!cancelled) setMajors(list);
      },
      () => {
        if (!cancelled) setFailed(true);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  useEffect(() => {
    if (!major) return;
    const url = new URL(window.location.href);
    url.searchParams.set("major", major.id);
    window.history.replaceState(window.history.state, "", url);
    if (focusSelect.current) selectRef.current?.focus();
    focusSelect.current = false;
  }, [major?.id]);

  function openTab(next: TabId) {
    if (next === tab) return;
    // Read before the switch: hiding the chat changes the page height.
    if (tab === "chat") chatScroll.current = window.scrollY;
    pendingScroll.current = next === "chat" ? chatScroll.current : 0;
    setTab(next);
  }

  // After the views have switched and before paint.
  useLayoutEffect(() => {
    if (pendingScroll.current === null) return;
    window.scrollTo(0, pendingScroll.current);
    pendingScroll.current = null;
  }, [tab]);

  function switchTo(id: string) {
    used.current = false;
    chatScroll.current = 0;
    setPending(null);
    setWanted(id);
  }

  function pick(id: string) {
    const next = majors?.find((m) => m.id === id);
    if (!next || next.id === major?.id) return;
    if (used.current) setPending(next);
    else switchTo(next.id);
  }

  function choose(id: string) {
    focusSelect.current = true;
    switchTo(id);
  }

  function markUsed() {
    used.current = true;
  }

  function content() {
    if (major) {
      // The keys remount both views for another major, which empties them.
      return (
        <>
          <Chat key={`chat-${major.id}`} hidden={tab !== "chat"} major={major} onUsed={markUsed} />
          <Planner key={`plan-${major.id}`} hidden={tab !== "plan"} major={major} onUsed={markUsed} />
        </>
      );
    }
    if (majors) {
      return (
        <section className="start" aria-labelledby={`${uid}-choose`}>
          <h2 id={`${uid}-choose`}>What's your major?</h2>
          <div className="majors">
            {majors.map((m) => (
              <button key={m.id} type="button" className="secondary" onClick={() => choose(m.id)}>
                {m.title}
              </button>
            ))}
          </div>
        </section>
      );
    }
    if (failed) {
      return (
        <div className="start">
          <p role="alert">Can't reach the advisor. Is the API running?</p>
          <button type="button" className="secondary" onClick={() => setAttempt((a) => a + 1)}>
            Try again
          </button>
        </div>
      );
    }
    return (
      <p className="start" role="status">
        Loading…
      </p>
    );
  }

  return (
    <div className="app">
      <header className="top">
        <h1>UW Advisor</h1>
        {majors && major && (
          <div className="top-side">
            <div className="major">
              <label htmlFor={`${uid}-major`}>Major</label>
              <select ref={selectRef} id={`${uid}-major`} value={major.id} onChange={(e) => pick(e.target.value)}>
                {majors.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.short}
                  </option>
                ))}
              </select>
            </div>
            <nav aria-label="Sections">
              {TABS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  className="tab"
                  aria-current={tab === t.id ? "page" : undefined}
                  onClick={() => openTab(t.id)}
                >
                  {t.label}
                </button>
              ))}
            </nav>
          </div>
        )}
      </header>

      <main>{content()}</main>

      {pending && (
        <SwitchDialog
          short={pending.short}
          opener={selectRef.current}
          onSwitch={() => switchTo(pending.id)}
          onCancel={() => setPending(null)}
        />
      )}
    </div>
  );
}
