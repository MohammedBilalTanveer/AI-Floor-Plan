// Global "the server is waking up" gate. The API runs on a free plan that sleeps after ~15 minutes without
// visitors and takes 30–60 s to start, so a sleeping server is an expected state, not an error. While it is
// starting, the page underneath stays visible but inert and this card explains the wait, then continues by
// itself. The polling lives in lib/server.ts (wakeServer); requests made meanwhile simply wait for it.
import { Check, LoaderCircle, Moon, RefreshCw, ServerCrash } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { FREE_HOSTING, retryNow, server, WAKE, wakeServer } from "../../lib/server";
import { Button, cx } from "../ui";
import { LogoMark } from "./AppShell";

type Phase = "hidden" | "waiting" | "success" | "leaving";
/** pages that work without the server, where the visitor may keep browsing while it wakes */
const BROWSABLE = ["/", "/demo"];

export function ServerWakeGate({ children }: { children: ReactNode }) {
  const status = useSyncExternalStore(server.subscribe, server.status);
  const [phase, setPhase] = useState<Phase>("hidden");
  const [skipped, setSkipped] = useState(false);
  const appRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    void wakeServer();
  }, []);

  useEffect(() => {
    if (status === "waking" || status === "down") {
      setPhase("waiting");
      return;
    }
    if (status !== "awake") return;
    setPhase((p) => (p === "waiting" ? "success" : p));
    const leave = setTimeout(() => setPhase((p) => (p === "success" ? "leaving" : p)), 1000);
    const hide = setTimeout(() => {
      setPhase((p) => (p === "leaving" ? "hidden" : p));
      setSkipped(false);
    }, 1500);
    return () => {
      clearTimeout(leave);
      clearTimeout(hide);
    };
  }, [status]);

  const visible = phase !== "hidden" && !(skipped && phase === "waiting");
  const blocking = visible && phase !== "leaving";

  // React 18 has no `inert` prop: set it on the wrapper so the page underneath can't be clicked or tabbed into.
  useEffect(() => {
    if (appRef.current) appRef.current.inert = blocking;
  }, [blocking]);
  useEffect(() => {
    if (blocking) cardRef.current?.focus({ preventScroll: true });
  }, [blocking]);

  const canSkip = BROWSABLE.includes(window.location.pathname) && status !== "down";

  return (
    <>
      <div ref={appRef} style={{ display: "contents" }}>
        {children}
      </div>
      {visible && (
        <div
          className={cx(
            "fixed inset-0 z-[60] overflow-y-auto bg-canvas/85 backdrop-blur-sm transition-opacity duration-500",
            phase === "leaving" ? "opacity-0" : "opacity-100",
          )}
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="wake-title"
          aria-describedby="wake-body"
        >
          <div className="flex min-h-full items-center justify-center px-4 py-10">
            <div ref={cardRef} tabIndex={-1} className="w-full max-w-md rounded-xl border border-line bg-surface p-7 text-center shadow-pop outline-none">
              <WakeCard
                phase={phase}
                down={status === "down"}
                onSkip={canSkip ? () => setSkipped(true) : undefined}
              />
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function useElapsedSeconds(active: boolean): number {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [active]);
  return active && server.wakingSince() ? Math.max(0, Math.floor((now - server.wakingSince()) / 1000)) : 0;
}

export function WakeCard({ phase, down, onSkip }: { phase: Phase; down: boolean; onSkip?: () => void }) {
  const ok = phase === "success" || phase === "leaving";
  const seconds = useElapsedSeconds(!ok && !down);
  const progress = ok ? 100 : Math.min(95, Math.round(((seconds * 1000) / WAKE.expectedMs) * 100));
  const slow = seconds * 1000 >= WAKE.expectedMs * 1.5;
  const steps: { label: string; state: "done" | "active" | "todo" }[] = [
    { label: "Starting the server", state: ok ? "done" : "active" },
    { label: "Connecting to your projects", state: ok ? "done" : "todo" },
    { label: "Ready", state: ok ? "done" : "todo" },
  ];

  const brand = (
    <div className="mx-auto mb-5 flex w-fit items-center gap-2.5">
      <LogoMark />
      <span className="font-display text-[17px] font-semibold tracking-tight text-ink">Planwright</span>
    </div>
  );

  if (down) {
    return (
      <>
        {brand}
        <ServerCrash className="mx-auto h-10 w-10 text-bad" aria-hidden />
        <h2 id="wake-title" role="status" className="mt-4 font-display text-xl text-ink">The server didn’t wake up</h2>
        <p id="wake-body" className="mt-2 text-sm leading-relaxed text-muted">
          It hasn’t answered for {Math.round(WAKE.giveUpMs / 60_000)} minutes. Please try again — if it keeps
          happening, the service may be down for maintenance.
        </p>
        <Button className="mt-6" icon={<RefreshCw className="h-4 w-4" />} onClick={() => void wakeServer()}>
          Try again
        </Button>
      </>
    );
  }

  return (
    <>
      {brand}
      <div className="relative mx-auto grid h-16 w-16 place-items-center">
        {!ok && <span className="absolute inset-0 rounded-full bg-accent/15 motion-safe:animate-ping" aria-hidden />}
        <span className={cx("relative grid h-16 w-16 place-items-center rounded-full", ok ? "bg-ok/15 text-ok" : "bg-accent-soft text-accent")}>
          {ok ? <Check className="h-8 w-8" strokeWidth={3} aria-hidden /> : <Moon className="h-7 w-7" aria-hidden />}
        </span>
      </div>

      <h2 id="wake-title" role="status" className="mt-5 font-display text-xl text-ink">
        {ok ? "Server is awake" : FREE_HOSTING ? "Please wait — the server is waking up" : "Connecting to the server…"}
      </h2>
      <p id="wake-body" className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted">
        {ok ? (
          "Everything is ready — continuing."
        ) : FREE_HOSTING ? (
          <>
            Planwright is hosted on a <strong className="font-medium text-ink">free plan</strong>, so the server
            sleeps after 15 minutes without visitors. Waking it takes about{" "}
            <strong className="font-medium text-ink">30–60 seconds</strong>. This page continues automatically —
            no need to refresh.
          </>
        ) : (
          "Waiting for the planning service to respond. If you are running it locally, check that the backend is started."
        )}
      </p>

      <div className="mx-auto mt-6 max-w-xs">
        <div className="h-1.5 overflow-hidden rounded-full bg-sunken" aria-hidden>
          <div
            className={cx("h-full rounded-full transition-[width] duration-1000 ease-linear", ok ? "bg-ok" : "bg-accent")}
            style={{ width: `${progress}%` }}
          />
        </div>
        {!ok && <p className="mt-2 text-xs tabular-nums text-muted" aria-live="off">Waiting {seconds} s</p>}
      </div>

      <ol className="mx-auto mt-5 grid max-w-[15rem] gap-2 text-left" aria-label="Start-up progress">
        {steps.map((s) => (
          <li key={s.label} className="flex items-center gap-3 text-sm">
            <span
              className={cx(
                "grid h-6 w-6 shrink-0 place-items-center rounded-full border",
                s.state === "done" && "border-ok/50 bg-ok/10 text-ok",
                s.state === "active" && "border-accent/50 bg-accent-soft text-accent",
                s.state === "todo" && "border-line text-muted/60",
              )}
            >
              {s.state === "done" ? (
                <Check className="h-3.5 w-3.5" strokeWidth={3} aria-hidden />
              ) : s.state === "active" ? (
                <LoaderCircle className="h-3.5 w-3.5 motion-safe:animate-spin" aria-hidden />
              ) : (
                <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden />
              )}
            </span>
            <span className={s.state === "todo" ? "text-muted" : "text-ink"}>{s.label}</span>
            <span className="sr-only">{s.state === "done" ? "(done)" : s.state === "active" ? "(in progress)" : "(waiting)"}</span>
          </li>
        ))}
      </ol>

      {!ok && slow && (
        <div className="mt-5 rounded-lg border border-warn/30 bg-warn/5 p-3 text-sm text-ink" role="status">
          <strong className="font-medium">Taking longer than usual.</strong>{" "}
          <span className="text-muted">We keep trying automatically.</span>
          <div className="mt-2">
            <Button size="sm" variant="secondary" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={() => void retryNow()}>
              Retry now
            </Button>
          </div>
        </div>
      )}

      {!ok && onSkip && (
        <button type="button" onClick={onSkip} className="mt-5 text-sm text-muted underline-offset-2 hover:text-ink hover:underline">
          Keep browsing while it wakes
        </button>
      )}
    </>
  );
}
