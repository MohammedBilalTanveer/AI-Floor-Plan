import { AlertTriangle, CheckCircle2, CircleHelp, Info, Loader2, ShieldQuestion, X, XCircle } from "lucide-react";
import {
  createContext, forwardRef, type KeyboardEvent as ReactKeyboardEvent, useCallback, useContext, useEffect, useId, useRef, useState,
  type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes,
} from "react";
import type { Severity } from "../../lib/types";
import { InfoButton } from "../help/Help";

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

type Variant = "primary" | "secondary" | "ghost" | "danger";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-white hover:bg-accent-ink",
  secondary: "bg-surface text-ink border border-line hover:bg-sunken",
  ghost: "text-ink hover:bg-sunken",
  danger: "bg-bad text-white hover:bg-bad/90",
};

const SIZES = { sm: "h-8 px-3 text-label gap-1.5", md: "h-10 px-4 text-sm gap-2", lg: "h-12 px-6 text-md gap-2" };

/** Button styling for links (avoids nesting a <button> inside an <a>). */
export function buttonCls(variant: Variant = "primary", size: keyof typeof SIZES = "md", className?: string): string {
  return cx("inline-flex items-center justify-center rounded-lg font-medium transition-colors", VARIANTS[variant], SIZES[size], className);
}

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant; size?: "sm" | "md" | "lg"; loading?: boolean; icon?: ReactNode;
}>(function Button({ variant = "primary", size = "md", loading, icon, className, children, disabled, ...rest }, ref) {
  return (
    <button
      ref={ref}
      className={cx("inline-flex items-center justify-center rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        VARIANTS[variant], SIZES[size], className)}
      disabled={disabled || loading}
      {...rest}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
});

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cx("card", className)}>{children}</div>;
}

const BADGE: Record<string, string> = {
  neutral: "bg-sunken text-muted",
  accent: "bg-accent-soft text-accent-ink",
  ok: "bg-ok/10 text-ok",
  warn: "bg-warn/10 text-warn",
  bad: "bg-bad/10 text-bad",
  unverified: "bg-unverified/10 text-unverified",
};

export function Badge({ tone = "neutral", children, className }: { tone?: keyof typeof BADGE; children: ReactNode; className?: string }) {
  return <span className={cx("inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium", BADGE[tone], className)}>{children}</span>;
}

export const SEVERITY_META: Record<Severity, { tone: keyof typeof BADGE; label: string; Icon: typeof Info }> = {
  fail: { tone: "bad", label: "Failed", Icon: XCircle },
  warning: { tone: "warn", label: "Warning", Icon: AlertTriangle },
  pass: { tone: "ok", label: "Passed", Icon: CheckCircle2 },
  unverified: { tone: "unverified", label: "Not verified", Icon: ShieldQuestion },
  info: { tone: "neutral", label: "Note", Icon: Info },
};

export function Field({ label, hint, error, children, htmlFor, optional, info }: {
  label: string; hint?: ReactNode; error?: string; children: ReactNode; htmlFor?: string; optional?: boolean;
  /** help topic id: shows an "i" button that explains this field */
  info?: string;
}) {
  return (
    <div>
      <div className="flex items-center gap-1.5">
        <label className="field-label" htmlFor={htmlFor}>
          {label} {optional && <span className="font-normal text-muted">(optional)</span>}
        </label>
        {info && <InfoButton topic={info} className="-mt-1.5" />}
      </div>
      {children}
      {error ? <p className="mt-1 text-xs font-medium text-bad" role="alert">{error}</p> : hint ? <p className="field-hint">{hint}</p> : null}
    </div>
  );
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean; suffix?: string }>(
  function Input({ className, invalid, suffix, ...rest }, ref) {
    const input = (
      <input ref={ref} aria-invalid={invalid || undefined}
        className={cx("input", invalid && "border-bad focus:border-bad focus:ring-bad/20", suffix && "pr-12", className)} {...rest} />
    );
    if (!suffix) return input;
    return (
      <div className="relative">
        {input}
        <span className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-xs text-muted">{suffix}</span>
      </div>
    );
  });

export function NumberInput({ value, onChange, ...rest }: Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> & {
  value: number | null; onChange: (v: number | null) => void; invalid?: boolean; suffix?: string;
}) {
  const [text, setText] = useState(value == null ? "" : String(value));
  useEffect(() => {
    setText((t) => (Number(t) === value || (t === "" && value == null) ? t : value == null ? "" : String(value)));
  }, [value]);
  return (
    <Input inputMode="decimal" value={text}
      onChange={(e) => {
        const t = e.target.value.replace(/[^\d.]/g, "");
        setText(t);
        onChange(t === "" || isNaN(Number(t)) ? null : Number(t));
      }} {...rest} />
  );
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={cx("input appearance-none bg-[length:16px] bg-[right_10px_center] bg-no-repeat pr-8", className)}
    style={{ backgroundImage: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%235B6470' stroke-width='2'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")" }}
    {...rest}>{children}</select>;
}

export function Toggle({ checked, onChange, label, description, id, info }: {
  checked: boolean; onChange: (v: boolean) => void; label: string; description?: string; id?: string; info?: string;
}) {
  const auto = useId();
  const tid = id ?? auto;
  return (
    <div className="flex items-start justify-between gap-4">
      <div>
        <span className="inline-flex items-center gap-1.5">
          <label htmlFor={tid} className="text-sm font-medium text-ink">{label}</label>
          {info && <InfoButton topic={info} />}
        </span>
        {description && <p className="text-xs text-muted">{description}</p>}
      </div>
      <button id={tid} type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)}
        className={cx("relative mt-0.5 inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors",
          checked ? "bg-accent" : "bg-line-strong")}>
        <span className={cx("inline-block h-5 w-5 rounded-full bg-white shadow transition-transform", checked ? "translate-x-5" : "translate-x-0.5")} />
      </button>
    </div>
  );
}

/** One choice of several. ``name`` names an option whose label is only an icon; ``hint`` is its tooltip (title).
 * Arrow keys move between the options, as in a radio group. */
export function Segmented<T extends string>({ value, options, onChange, ariaLabel, size = "md", nowrap, className }: {
  value: T | null; options: { value: T; label: ReactNode; name?: string; hint?: string; disabled?: boolean }[]; onChange: (v: T) => void;
  ariaLabel: string; size?: "sm" | "md"; nowrap?: boolean; className?: string;
}) {
  const onKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const keys = ["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp"];
    if (!keys.includes(e.key)) return;
    const live = options.filter((o) => !o.disabled);
    const i = live.findIndex((o) => o.value === value);
    const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1;
    const next = live[(i + step + live.length) % live.length];
    if (!next) return;
    e.preventDefault();
    onChange(next.value);
    requestAnimationFrame(() => (e.currentTarget?.querySelector<HTMLElement>(`[data-value="${next.value}"]`))?.focus());
  };
  return (
    <div role="radiogroup" aria-label={ariaLabel} onKeyDown={onKey}
      className={cx("inline-flex rounded-lg border border-line bg-sunken p-0.5", nowrap ? "flex-nowrap" : "flex-wrap", className)}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          aria-label={o.name} title={o.hint} data-value={o.value} disabled={o.disabled}
          tabIndex={value === null ? 0 : value === o.value ? 0 : -1}
          className={cx("hit whitespace-nowrap rounded-md font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40", size === "sm" ? "px-2.5 py-1 text-xs" : "px-3.5 py-1.5 text-sm",
            value === o.value ? "bg-surface text-ink shadow-sm ring-1 ring-line" : "text-muted hover:text-ink")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx("h-4 w-4 animate-spin text-accent", className)} aria-label="Loading" />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("animate-pulse rounded-md bg-sunken", className)} />;
}

export function Alert({ tone = "info", title, children, action }: {
  tone?: "info" | "warn" | "bad" | "ok"; title?: ReactNode; children?: ReactNode; action?: ReactNode;
}) {
  const map = {
    info: ["border-line bg-sunken/60", Info, "text-muted"],
    warn: ["border-warn/30 bg-warn/5", AlertTriangle, "text-warn"],
    bad: ["border-bad/30 bg-bad/5", XCircle, "text-bad"],
    ok: ["border-ok/30 bg-ok/5", CheckCircle2, "text-ok"],
  } as const;
  const [cls, Icon, ic] = map[tone];
  return (
    <div className={cx("flex gap-3 rounded-lg border p-3.5 text-sm", cls)} role={tone === "bad" ? "alert" : "status"}>
      <Icon className={cx("mt-0.5 h-4 w-4 shrink-0", ic)} aria-hidden />
      <div className="min-w-0 flex-1">
        {title && <p className="font-medium text-ink">{title}</p>}
        {children && <div className="mt-0.5 text-muted">{children}</div>}
      </div>
      {action}
    </div>
  );
}

export function EmptyState({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-line bg-surface px-6 py-14 text-center">
      <div className="mb-3 text-muted">{icon ?? <CircleHelp className="h-8 w-8" />}</div>
      <h3 className="font-display text-lg text-ink">{title}</h3>
      {children && <div className="mt-1 max-w-md text-sm text-muted">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function Dialog({ open, onClose, title, children, footer, width = "max-w-lg" }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; width?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      prev?.focus?.();
    };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-ink/30" onClick={onClose} aria-hidden />
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title}
        className={cx("relative w-full rounded-xl border border-line bg-surface shadow-pop outline-none", width)}>
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <h2 className="font-display text-lg">{title}</h2>
          <button onClick={onClose} className="rounded-md p-1 text-muted hover:bg-sunken hover:text-ink" aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="max-h-[70vh] overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

type Toast = { id: number; tone: "ok" | "bad" | "info"; text: string };
const ToastCtx = createContext<(t: Omit<Toast, "id">) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random();
    setToasts((x) => [...x, { ...t, id }]);
    setTimeout(() => setToasts((x) => x.filter((y) => y.id !== id)), 5000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={cx("pointer-events-auto rounded-lg border bg-surface px-4 py-3 text-sm shadow-pop",
            t.tone === "bad" ? "border-bad/30" : t.tone === "ok" ? "border-ok/30" : "border-line")}>
            <span className={cx("mr-2 font-medium", t.tone === "bad" ? "text-bad" : t.tone === "ok" ? "text-ok" : "text-ink")}>
              {t.tone === "bad" ? "Error" : t.tone === "ok" ? "Done" : "Note"}
            </span>
            {t.text}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);
