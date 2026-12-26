import { useEffect, useRef } from "react";
import { HL } from "./kernel.js";
import { LIFT, mount } from "./staircase.js";

/** The staircase of the start page. Decoration: it has no text and can't be focused. */
export default function Steps() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const stage = ref.current;
    if (!stage) return;
    // Anything the browser can't do leaves the box empty and the page as it was.
    try {
      HL.inject(document);
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("viewBox", "0 0 400 320");
      stage.appendChild(svg);
      // The read-out is for the workbench; here nothing shows it.
      const figure = mount({ stage, svg, read: { textContent: "" } }, LIFT);
      return () => {
        figure.destroy();
        svg.remove();
      };
    } catch {
      stage.replaceChildren();
    }
  }, []);
  return <div ref={ref} className="steps" data-hairline="steps" aria-hidden="true" />;
}
