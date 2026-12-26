import { useEffect, useId, useRef } from "react";
import type { KeyboardEvent } from "react";

interface Props {
  short: string;
  opener: HTMLElement | null;
  onSwitch: () => void;
  onCancel: () => void;
}

export default function SwitchDialog({ short, opener, onSwitch, onCancel }: Props) {
  const titleId = useId();
  const switchRef = useRef<HTMLButtonElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const onCancelRef = useRef(onCancel);
  onCancelRef.current = onCancel;

  useEffect(() => {
    // Cancel has the focus, so that Enter alone clears nothing.
    cancelRef.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape") return;
      // The question is on top: nothing under it closes with the same key.
      e.preventDefault();
      onCancelRef.current();
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.body.style.overflow = previousOverflow;
      opener?.focus();
    };
  }, [opener]);

  // With two buttons, Tab and Shift+Tab both go to the other one.
  function trapTab(e: KeyboardEvent) {
    if (e.key !== "Tab") return;
    e.preventDefault();
    (document.activeElement === cancelRef.current ? switchRef : cancelRef).current?.focus();
  }

  return (
    <div
      className="backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onCancel();
      }}
    >
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} onKeyDown={trapTab}>
        <p id={titleId}>{`Switch to ${short}? This clears your chat and plan.`}</p>
        <div className="actions">
          <button ref={switchRef} type="button" className="primary" onClick={onSwitch}>
            Switch
          </button>
          <button ref={cancelRef} type="button" className="secondary" onClick={onCancel}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}
