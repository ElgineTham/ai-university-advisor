import { useLayoutEffect, useRef, useState } from "react";
import Chat from "./Chat";
import Planner from "./Planner";

const TABS = [
  { id: "chat", label: "Chat" },
  { id: "plan", label: "Plan" },
] as const;

type TabId = (typeof TABS)[number]["id"];

export default function App() {
  const [tab, setTab] = useState<TabId>("chat");
  const chatScroll = useRef(0);
  const pendingScroll = useRef<number | null>(null);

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

  return (
    <div className="app">
      <header className="top">
        <h1>UW CS Advisor</h1>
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
      </header>

      <main>
        <Chat hidden={tab !== "chat"} />
        <Planner hidden={tab !== "plan"} />
      </main>
    </div>
  );
}
