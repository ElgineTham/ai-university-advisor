export declare const LIFT: number;
export declare function mount(
  host: { stage: HTMLElement; svg: SVGSVGElement; read: { textContent: string | null } },
  value: number,
): { set: (value: number) => void; destroy: () => void };
