// Primitives of the 3D design workspace ("studio"): compact icon buttons with tooltips, grouped tool rows, popovers
// that close on Escape and on a click outside, disclosure groups, a search field, filter chips, a compact empty state
// and a confirm dialog for destructive actions. They use the same tokens as the rest of Planwright (styles/index.css),
// so the workspace looks like the app, only denser.

import { ChevronDown, ChevronRight, Search, X } from "lucide-react";
import {
  type ButtonHTMLAttributes, forwardRef, type KeyboardEvent, type ReactNode, type RefObject, useEffect, useId, useRef,
} from "react";
import { cx, Dialog } from "./index";

/** A tooltip shown on hover and keyboard focus. Decorative for assistive tech (the control carries its own name);
 * never the only place an essential action is explained. */
export function Tooltip({ text, side = "bottom", align = "center", children, className }: {
  text: ReactNode; side?: "bottom" | "top" | "left"; align?: "center" | "start" | "end"; children: ReactNode; className?: string;
}) {
  const pos = side === "top" ? "bottom-full mb-1.5" : side === "left" ? "right-full mr-1.5 top-1/2 -translate-y-1/2" : "top-full mt-1.5";
  const h = side === "left" ? "" : align === "start" ? "left-0" : align === "end" ? "right-0" : "left-1/2 -translate-x-1/2";
  return (
    <span className={cx("group/tt relative inline-flex", className)}>
      {children}
      <span aria-hidden className={cx("pointer-events-none absolute z-50 w-max max-w-[240px] rounded-md bg-ink px-2 py-1 text-2xs font-medium leading-snug text-white opacity-0 shadow-pop transition-opacity delay-300 duration-150",
        "group-hover/tt:opacity-100 group-focus-within/tt:opacity-100 group-has-[:disabled]/tt:delay-0", pos, h)}>
        {text}
      </span>
    </span>
  );
}

type Tone = "default" | "accent" | "danger";

/** A square button showing only an icon: it always has an accessible name (``label``) and a tooltip (``tip``, else
 * the label). ``pressed`` makes it a toggle. */
export const IconButton = forwardRef<HTMLButtonElement, Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> & {
  label: string; icon: ReactNode; tip?: ReactNode; pressed?: boolean; size?: "sm" | "md"; tone?: Tone; tipSide?: "bottom" | "top" | "left";
  tipAlign?: "center" | "start" | "end"; bare?: boolean;
}>(function IconButton({ label, icon, tip, pressed, size = "md", tone = "default", tipSide, tipAlign, bare, className, ...rest }, ref) {
  return (
    <Tooltip text={tip ?? label} side={tipSide} align={tipAlign}>
      <button ref={ref} type="button" aria-label={label} aria-pressed={pressed} {...rest}
        className={cx("hit inline-flex shrink-0 items-center justify-center rounded-lg transition-colors disabled:cursor-not-allowed disabled:opacity-40",
          size === "sm" ? "h-7 w-7" : "h-8 w-8",
          !bare && "border",
          pressed ? "border-accent/40 bg-accent-soft text-accent-ink"
            : tone === "danger" ? "border-line text-bad hover:bg-bad/5"
              : tone === "accent" ? "border-accent bg-accent text-white hover:bg-accent-ink"
                : "border-line bg-surface text-ink hover:bg-sunken",
          bare && "border-transparent bg-transparent",
          className)}>
        {icon}
      </button>
    </Tooltip>
  );
});

/** A labelled tool button (icon and a short word), the toolbar's usual control. */
export const ToolButton = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & {
  icon?: ReactNode; active?: boolean; primary?: boolean; compact?: boolean;
}>(function ToolButton({ icon, active, primary, compact, className, children, ...rest }, ref) {
  return (
    <button ref={ref} type="button" {...rest}
      className={cx("hit inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        compact ? "px-2" : "px-2.5",
        primary ? "bg-accent text-white shadow-sm hover:bg-accent-ink"
          : active ? "border border-accent/40 bg-accent-soft text-accent-ink"
            : "border border-line bg-surface text-ink hover:bg-sunken",
        className)}>
      {icon}{children}
    </button>
  );
});

/** A thin divider between groups of tools. */
export function ToolDivider({ className }: { className?: string }) {
  return <span aria-hidden className={cx("mx-1 h-5 w-px shrink-0 bg-line", className)} />;
}

/** Closes a popover on Escape and on a pointer press outside ``ref`` (and outside ``also``, its trigger). */
export function useDismiss(ref: RefObject<HTMLElement>, open: boolean, onClose: () => void, also?: RefObject<HTMLElement>) {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    if (!open) return;
    const down = (e: PointerEvent) => {
      const t = e.target as Node;
      if (ref.current?.contains(t) || also?.current?.contains(t)) return;
      close.current();
    };
    const key = (e: globalThis.KeyboardEvent) => { if (e.key === "Escape") close.current(); };
    document.addEventListener("pointerdown", down);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", down);
      document.removeEventListener("keydown", key);
    };
  }, [open, ref, also]);
}

/** A floating panel under a trigger. The caller owns ``open``; Escape and a click outside close it. */
export function Popover({ open, onClose, anchor, children, label, role = "group", align = "start", width = "w-64", className }: {
  open: boolean; onClose: () => void; anchor?: RefObject<HTMLElement>; children: ReactNode; label: string;
  role?: "group" | "menu" | "dialog"; align?: "start" | "end"; width?: string; className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useDismiss(ref, open, onClose, anchor);
  if (!open) return null;
  return (
    <div ref={ref} role={role} aria-label={label} data-popover
      className={cx("absolute top-full z-30 mt-1.5 max-h-[min(70vh,520px)] overflow-y-auto rounded-xl border border-line bg-surface p-2 text-xs shadow-pop animate-fade-in",
        align === "end" ? "right-0" : "left-0", width, className)}>
      {children}
    </div>
  );
}

/** A small heading inside a popover or panel. */
export function SectionTitle({ children, className, action }: { children: ReactNode; className?: string; action?: ReactNode }) {
  return (
    <div className={cx("flex items-center justify-between gap-2", className)}>
      <h3 className="text-xs font-semibold text-ink">{children}</h3>
      {action}
    </div>
  );
}

/** A header that opens and closes its content (several may be open at once). */
export function Disclosure({ open, onToggle, header, children, className, headerClassName, id }: {
  open: boolean; onToggle: () => void; header: ReactNode; children: ReactNode; className?: string; headerClassName?: string; id?: string;
}) {
  const auto = useId();
  const cid = id ?? `dc${auto}`;
  return (
    <div className={className}>
      <button type="button" aria-expanded={open} aria-controls={cid} onClick={onToggle}
        className={cx("flex w-full items-center gap-2 text-left transition-colors", headerClassName)}>
        {open ? <ChevronDown className="h-4 w-4 shrink-0 text-muted" aria-hidden /> : <ChevronRight className="h-4 w-4 shrink-0 text-muted" aria-hidden />}
        {header}
      </button>
      {open && <div id={cid}>{children}</div>}
    </div>
  );
}

export function SearchInput({ value, onChange, placeholder, label, className }: {
  value: string; onChange: (v: string) => void; placeholder: string; label: string; className?: string;
}) {
  return (
    <div className={cx("relative", className)}>
      <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" aria-hidden />
      <input type="search" aria-label={label} value={value} placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e: KeyboardEvent<HTMLInputElement>) => { if (e.key === "Escape" && value) { e.stopPropagation(); onChange(""); } }}
        className="h-8 w-full rounded-lg border border-line bg-surface pl-8 pr-7 text-xs text-ink placeholder:text-muted/80 hover:border-line-strong focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20 [&::-webkit-search-cancel-button]:hidden" />
      {value && (
        <button type="button" aria-label="Clear the search" onClick={() => onChange("")}
          className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-muted hover:bg-sunken hover:text-ink">
          <X className="h-3.5 w-3.5" />
        </button>
      )}
    </div>
  );
}

export function FilterChip({ active, onClick, children, count }: { active: boolean; onClick: () => void; children: ReactNode; count?: number }) {
  return (
    <button type="button" aria-pressed={active} onClick={onClick}
      className={cx("hit inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2.5 text-2xs font-medium transition-colors",
        active ? "border-accent bg-accent-soft text-accent-ink" : "border-line bg-surface text-muted hover:border-line-strong hover:text-ink")}>
      {children}{count !== undefined && <span className="tabular-nums opacity-70">{count}</span>}
    </button>
  );
}

/** A compact empty state for panels (the page-sized one is ``EmptyState``). */
export function PanelEmpty({ icon, title, children, action, className }: {
  icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode; className?: string;
}) {
  return (
    <div className={cx("flex flex-col items-center rounded-xl border border-dashed border-line bg-paper px-4 py-6 text-center", className)}>
      {icon && <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-full bg-accent-soft text-accent">{icon}</div>}
      <p className="text-sm font-medium text-ink">{title}</p>
      {children && <div className="mt-1 max-w-xs text-xs leading-relaxed text-muted">{children}</div>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

/** Asks before a destructive or broad action (never for a reversible styling change). */
export function ConfirmDialog({ open, title, children, confirmLabel, onConfirm, onCancel, danger = true }: {
  open: boolean; title: string; children: ReactNode; confirmLabel: string; onConfirm: () => void; onCancel: () => void; danger?: boolean;
}) {
  return (
    <Dialog open={open} onClose={onCancel} title={title} width="max-w-md"
      footer={(
        <>
          <button type="button" onClick={onCancel} className="h-9 rounded-lg border border-line px-3 text-sm font-medium hover:bg-sunken">Cancel</button>
          <button type="button" onClick={onConfirm}
            className={cx("h-9 rounded-lg px-3 text-sm font-medium text-white", danger ? "bg-bad hover:bg-bad/90" : "bg-accent hover:bg-accent-ink")}>
            {confirmLabel}
          </button>
        </>
      )}>
      <div className="text-sm text-muted">{children}</div>
    </Dialog>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="rounded border border-line bg-sunken px-1 font-sans text-[10px] font-medium text-ink">{children}</kbd>;
}

/** Arrow keys move focus between the elements matching ``selector`` inside a container (a roving list or tablist). */
export function arrowFocus(e: KeyboardEvent<HTMLElement>, selector: string, keys: { next: string[]; prev: string[] } = { next: ["ArrowDown", "ArrowRight"], prev: ["ArrowUp", "ArrowLeft"] }): HTMLElement | null {
  const all = [...e.currentTarget.querySelectorAll<HTMLElement>(selector)].filter((el) => !el.hasAttribute("disabled"));
  const i = all.indexOf(document.activeElement as HTMLElement);
  let to: HTMLElement | undefined;
  if (keys.next.includes(e.key)) to = all[(i + 1) % all.length];
  else if (keys.prev.includes(e.key)) to = all[(i - 1 + all.length) % all.length];
  else if (e.key === "Home") to = all[0];
  else if (e.key === "End") to = all[all.length - 1];
  if (!to) return null;
  e.preventDefault();
  to.focus();
  return to;
}
