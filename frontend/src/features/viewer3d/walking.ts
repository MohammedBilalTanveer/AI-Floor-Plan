// Walking on foot, shared by the first-person Walk rig and the third-person Character rig: speeds and the keys held.

import { type MutableRefObject, useEffect, useRef } from "react";

export const WALK_SPEED = 1.8; // m/s, an easy indoor pace
export const RUN_SPEED = 4;

/** The keys held down for walking (W A S D, arrows, Shift), ignored while typing in a field; all released when the
 * window loses focus (a key let go in another window must not keep walking). */
export function useWalkKeys(): MutableRefObject<Set<string>> {
  const keys = useRef(new Set<string>());
  useEffect(() => {
    const typing = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
    };
    const MOVE = new Set(["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]);
    const down = (e: KeyboardEvent) => {
      if (typing(e)) return;
      keys.current.add(e.code);
      if (MOVE.has(e.code)) e.preventDefault(); // arrows would scroll the page
    };
    const up = (e: KeyboardEvent) => keys.current.delete(e.code);
    const blur = () => keys.current.clear(); // a key released in another window must not keep walking
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", blur);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", blur);
    };
  }, []);

  return keys;
}
