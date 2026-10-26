import { BookOpen, ChevronDown } from "lucide-react";
import { useState, type ReactNode } from "react";
import { cx } from "../ui";

const KEY = "planwright.legend.open";

/** Starts collapsed so it never hides the drawing; once opened it stays open on later visits. */
function readOpen(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

/** Small drawings of each plan symbol, matching the server renderer's colours. */
const ICONS: Record<string, ReactNode> = {
  entrance: <path d="M4 12h11M11 7l5 5-5 5" fill="none" stroke="#C2410C" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />,
  door: <><path d="M5 19V5" stroke="#30363C" strokeWidth="2.5" /><path d="M5 5a14 14 0 0 1 14 14" fill="none" stroke="#6B7280" strokeWidth="1.5" strokeDasharray="3 2" /></>,
  opening: <><path d="M6 6v12M18 6v12" stroke="#30363C" strokeWidth="2.5" /><path d="M6 12h12" stroke="#CBD2C8" strokeWidth="1" strokeDasharray="2 2" /></>,
  window: <><rect x="3" y="9" width="18" height="6" fill="#fff" stroke="#2A7FA8" strokeWidth="1.5" /><path d="M3 12h18" stroke="#2A7FA8" strokeWidth="1.5" /></>,
  walls: <><rect x="3" y="7" width="8" height="10" fill="#2B2F33" /><rect x="14" y="9" width="7" height="6" fill="#4A5056" /></>,
  stairs: <><path d="M5 4v16M10 4v16M15 4v16" stroke="#8B949C" strokeWidth="1.2" /><path d="M7 18V6h10" fill="none" stroke="#0F766E" strokeWidth="2" /><path d="M14 3l4 3-4 3z" fill="#0F766E" /></>,
  lift: <><rect x="5" y="4" width="14" height="16" fill="#fff" stroke="#30363C" strokeWidth="1.6" /><path d="M5 4l14 16M19 4L5 20" stroke="#8B949C" strokeWidth="1.2" /></>,
  parking: <><rect x="2" y="5" width="20" height="14" fill="#ECEFEA" stroke="#8B949C" strokeDasharray="3 2" /><path d="M2 13l8-8M8 19l12-12" stroke="#CBD2C8" strokeWidth="2" /><rect x="6" y="9" width="12" height="6" rx="2" fill="none" stroke="#6B7280" strokeWidth="1.6" /></>,
  terrace: <><rect x="2" y="5" width="20" height="14" fill="#EEF6FB" stroke="#5B9BC4" strokeDasharray="2 2" /><circle cx="7" cy="10" r="1.4" fill="#A9CFE6" /><circle cx="14" cy="14" r="1.4" fill="#A9CFE6" /><circle cx="18" cy="9" r="1.4" fill="#A9CFE6" /></>,
  setback: <path d="M3 12h18" stroke="#9AA4AD" strokeWidth="2" strokeDasharray="4 3" />,
  zones: <><path d="M9 3v18M15 3v18M3 9h18M3 15h18" stroke="#C08A2B" strokeWidth="1.2" strokeDasharray="2 2" /><text x="12" y="13.5" fontSize="6" textAnchor="middle" fill="#B7791F" fontWeight="800">C</text></>,
};

const ITEMS: { icon: keyof typeof ICONS; label: string; hint: string }[] = [
  { icon: "entrance", label: "Main entrance", hint: "Orange arrow: where you walk in from the road" },
  { icon: "entrance", label: "Side entrance", hint: "Same arrow marked SIDE ENTRANCE: a second door (corner plots)" },
  { icon: "door", label: "Door", hint: "Dashed arc shows which way it opens" },
  { icon: "opening", label: "Open passage", hint: "A gap in the wall with no door" },
  { icon: "window", label: "Window / ventilator", hint: "Blue frame in an outer wall" },
  { icon: "walls", label: "Walls", hint: "Thick = outer wall, thinner = inner wall" },
  { icon: "stairs", label: "Stairs", hint: "Arrow points up; the note says which floor" },
  { icon: "lift", label: "Lift", hint: "Box with a cross, beside the stairs on every floor" },
  { icon: "lift", label: "Void (double height)", hint: "Large crossed area upstairs: open to the room below" },
  { icon: "lift", label: "Duct", hint: "Small crossed box in an apartment's core: pipes and cables" },
  { icon: "parking", label: "Car parking", hint: "Grey stripes and a car — ground floor, open to the road" },
  { icon: "terrace", label: "Open terrace", hint: "Blue dots — an open-to-sky area on an upper floor" },
  { icon: "setback", label: "Setback line", hint: "Open space kept clear inside the plot boundary" },
  { icon: "zones", label: "Vastu zones", hint: "Shown when the Vastu grid is on: nine parts of the house" },
];

/** "How to read this plan" — plain-word key to every symbol on the drawing. */
export function PlanLegend({ className }: { className?: string }) {
  const [open, setOpen] = useState(readOpen);
  const toggle = () => {
    setOpen((o) => {
      try {
        localStorage.setItem(KEY, o ? "0" : "1");
      } catch {
        /* ignore */
      }
      return !o;
    });
  };
  return (
    <div className={cx("pointer-events-auto max-w-[19rem] rounded-lg border border-line bg-surface/95 shadow-card backdrop-blur", className)}>
      <button type="button" onClick={toggle} aria-expanded={open}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-[12px] font-semibold text-ink">
        <BookOpen className="h-3.5 w-3.5 text-accent" aria-hidden />
        How to read this plan
        <ChevronDown className={cx("ml-auto h-3.5 w-3.5 text-muted transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <ul className="max-h-[42vh] space-y-2 overflow-y-auto border-t border-line px-3 py-2.5" aria-label="Plan legend">
          {ITEMS.map((it) => (
            <li key={it.label} className="flex items-start gap-2.5">
              <svg viewBox="0 0 24 24" className="mt-0.5 h-5 w-6 shrink-0" aria-hidden>{ICONS[it.icon]}</svg>
              <span className="min-w-0">
                <span className="block text-[12px] font-medium leading-tight text-ink">{it.label}</span>
                <span className="block text-[11px] leading-snug text-muted">{it.hint}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
