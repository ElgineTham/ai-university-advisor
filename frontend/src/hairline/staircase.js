/**
 * Steps: a staircase of twelve blocks in four flights of three, climbing away
 * from the viewer, one block per quarter. The block under the pointer lifts,
 * and every block after it follows, staggered outwards on the 700ms curve.
 *
 * The farther blocks are the taller ones, so no step hides the top of another;
 * they are appended first. Each block leaves its footprint on the ground.
 */
import { HL } from "./kernel.js";

const {
  Cam, clamp, facing, fit, mk, poly, prism, proj, put, rings, ringAt, solid,
  tdone, tset, tval, tween, disposer, pointer, register,
} = HL;

const N = 12, W = 54, D = 15, FLIGHT = 11, H0 = 8, RISE = 7;
/** Block i's footprint runs from y to y + D; later blocks have smaller y, up and to the right. */
const yOf = (i) => (N - 1 - i) * D + Math.floor((N - 1 - i) / 3) * FLIGHT;
const hOf = (i) => H0 + i * RISE;
const MAXLIFT = 22;

function mount({ stage, svg, read }, value) {
  const bag = disposer();
  let lift = value;

  // Fitted with the last flight raised as far as it goes, so nothing leaves the frame.
  const C = Cam(45, 0.5, 1.42);
  fit(C, [
    [0, yOf(0) + D, 0], [W, yOf(0) + D, 0], [W, yOf(0), 0],
    [0, yOf(N - 1), hOf(N - 1) + MAXLIFT], [W, yOf(N - 1), hOf(N - 1) + MAXLIFT], [0, yOf(N - 1) + D, hOf(N - 1) + MAXLIFT],
  ], 200, 166);
  const P = proj(C), front = facing(C);

  const ground = mk("g", {}, svg), g = mk("g", {}, svg);
  const blocks = [];
  // far to near: the last quarter first
  for (let i = N - 1; i >= 0; i--) {
    const [ring, inner] = rings(0, yOf(i), W, yOf(i) + D, 2.2, 1.4);
    mk("path", { d: poly(ringAt(P, ring, 0)), class: "nf lo" }, ground);
    const el = solid(g);
    blocks[i] = { ring, inner, el, z: tween(0), drawn: null };
  }

  function draw(i, z) {
    const b = blocks[i];
    if (b.drawn === z) return;
    b.drawn = z;
    put(b.el, prism(P, front, b.ring, b.inner, z, z + hOf(i)));
  }

  const B = register(stage, (_dt, now) => {
    let moving = false;
    blocks.forEach((b, i) => {
      draw(i, tval(b.z, now));
      if (!tdone(b.z, now)) moving = true;
    });
    return moving;
  });
  bag.add(B.unregister);

  // Picking reads the resting pose only: the block whose resting top is nearest the pointer across the screen.
  const rest = blocks.map((_, i) => P(W / 2, yOf(i) + D / 2, hOf(i)));
  const step = Math.abs(rest[1][0] - rest[0][0]);
  function hit([x, y]) {
    if (x < rest[0][0] - 2.5 * step || x > rest[N - 1][0] + 2.5 * step || y < 10 || y > 310) return -1;
    let best = 0;
    rest.forEach((p, i) => { if (Math.abs(p[0] - x) < Math.abs(rest[best][0] - x)) best = i; });
    return best;
  }

  const bright = (a) => blocks.forEach((b, i) => b.el.sil.classList.toggle("hi", i === a));
  // At rest the eye starts at the first quarter.
  bright(0);

  let act = -1;
  /** Lifts block a and all after it (-1 sets them down), spreading out from the block chosen or let go. */
  function setActive(a, force) {
    if (a === act && !force) return;
    const now = performance.now(), from = a >= 0 ? a : act;
    act = a;
    blocks.forEach((b, i) => tset(b.z, a >= 0 && i >= a ? clamp(lift, 0, MAXLIFT) : 0, now, Math.abs(i - from) * 40));
    bright(a < 0 ? 0 : a);
    read.textContent = a < 0 ? "rest" : "quarter " + (a + 1);
    B.wake();
  }

  bag.add(pointer(stage, { move: (p) => setActive(hit(p)), leave: () => setActive(-1) }));
  bag.add(() => svg.replaceChildren());

  return {
    set: (v) => { lift = v; if (act >= 0) setActive(act, true); },
    destroy: bag.dispose,
  };
}

/** The lift at the middle of the figure's range. */
const LIFT = 14;

export { mount, LIFT };
