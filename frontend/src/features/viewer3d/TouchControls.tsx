// On-screen controls for walking on phones and tablets (useTouchUI): a joystick to walk and side-step (the view
// still turns by dragging), an action button (E: ride the lift, take the stairs up or down) and a run toggle.

import { type MutableRefObject, type PointerEvent, useEffect, useRef, useState } from "react";
import { cx } from "../../components/ui";
import type { WalkInput } from "./CameraRigs";

const RADIUS = 44; // px the knob travels

/** Phones and tablets: a touch screen, or a window too narrow for a keyboard-and-mouse layout. Laptops and
 * desktops walk with the keyboard and keep the screen clear. */
export function useTouchUI(): boolean {
  const query = "(pointer: coarse), (max-width: 1023px)";
  const get = () => {
    try { return window.matchMedia(query).matches; } catch { return false; }
  };
  const [touch, setTouch] = useState(get);
  useEffect(() => {
    let mq: MediaQueryList;
    try { mq = window.matchMedia(query); } catch { return; }
    const on = () => setTouch(mq.matches);
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  return touch;
}

export function Joystick({ walk }: { walk: MutableRefObject<WalkInput> }) {
  const base = useRef<HTMLDivElement>(null);
  const [knob, setKnob] = useState<[number, number]>([0, 0]);
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const r = base.current!.getBoundingClientRect();
    let [dx, dy] = [e.clientX - (r.left + r.width / 2), e.clientY - (r.top + r.height / 2)];
    const d = Math.hypot(dx, dy);
    if (d > RADIUS) [dx, dy] = [(dx * RADIUS) / d, (dy * RADIUS) / d];
    setKnob([dx, dy]);
    // a small dead zone, so a resting thumb does not creep
    const k = (v: number) => (Math.abs(v) < 6 ? 0 : v / RADIUS);
    walk.current.forward = -k(dy);
    walk.current.strafe = k(dx);
  };
  const end = () => {
    setKnob([0, 0]);
    walk.current.forward = 0;
    walk.current.strafe = 0;
  };
  return (
    <div ref={base} role="application" aria-label="Walk joystick: drag to walk and step sideways"
      className="relative h-28 w-28 touch-none select-none rounded-full border-2 border-white/60 bg-ink/35 shadow-lg backdrop-blur-sm"
      onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); move(e); }}
      onPointerMove={(e) => { if (e.buttons) move(e); }}
      onPointerUp={end} onPointerCancel={end} onLostPointerCapture={end}>
      <span className="pointer-events-none absolute inset-0 m-auto h-1.5 w-1.5 rounded-full bg-white/50" />
      <div className="pointer-events-none absolute h-12 w-12 rounded-full border border-line bg-surface/95 shadow-md"
        style={{ left: 56 - 24 + knob[0], top: 56 - 24 + knob[1] }} />
    </div>
  );
}

/** The action button: what E does here (or disabled with nothing to do), and the run toggle beside it. */
export function ActionButtons({ action, onAction, running, onRun }: {
  action: string | null; onAction: () => void; running: boolean; onRun: () => void;
}) {
  return (
    <div className="flex items-end gap-2">
      <button type="button" onClick={onRun} aria-pressed={running} title="Run (Shift)"
        className={cx("h-12 w-12 select-none rounded-full border-2 text-[11px] font-semibold shadow-lg backdrop-blur-sm",
          running ? "border-accent bg-accent text-white" : "border-white/60 bg-ink/35 text-white")}>
        Run
      </button>
      <div className="flex flex-col items-center gap-1">
        {action && <span className="max-w-[9rem] rounded bg-ink/75 px-1.5 py-0.5 text-center text-[10px] leading-tight text-white">{action}</span>}
        <button type="button" onClick={onAction} disabled={!action} aria-label={action ? `E: ${action}` : "E: nothing to do here"}
          title={action ? `E: ${action}` : "E: walk up to the lift or the stairs"}
          className={cx("h-16 w-16 select-none rounded-full border-2 text-xl font-bold shadow-lg backdrop-blur-sm",
            action ? "border-accent bg-accent text-white" : "border-white/50 bg-ink/30 text-white/60")}>
          E
        </button>
      </div>
    </div>
  );
}
