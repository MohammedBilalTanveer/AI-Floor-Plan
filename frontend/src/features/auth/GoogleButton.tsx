import { useEffect, useRef, useState } from "react";
import { cx, Skeleton } from "../../components/ui";

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (cfg: { client_id: string; callback: (r: { credential: string }) => void; ux_mode?: string; auto_select?: boolean }) => void;
          renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void;
        };
      };
    };
  }
}

const SCRIPT = "https://accounts.google.com/gsi/client";
let loader: Promise<void> | null = null;

function loadGoogle(): Promise<void> {
  loader ??= new Promise<void>((resolve, reject) => {
    if (window.google?.accounts?.id) return resolve();
    const s = document.createElement("script");
    s.src = SCRIPT;
    s.async = true;
    s.defer = true;
    s.onload = () => resolve();
    s.onerror = () => {
      loader = null;
      reject(new Error("Google sign-in could not be loaded"));
    };
    document.head.appendChild(s);
  });
  return loader;
}

type GoogleText = "signin_with" | "signup_with" | "continue_with";
const LABELS: Record<GoogleText, string> = { signin_with: "Sign in with Google", signup_with: "Sign up with Google", continue_with: "Continue with Google" };

export function GoogleLogo({ className = "h-[18px] w-[18px]" }: { className?: string }) {
  return (
    <svg viewBox="0 0 48 48" className={className} aria-hidden>
      <path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.6-.4-3.9z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.6-.4-3.9z" />
    </svg>
  );
}

/** Our own button in Google's style, shown when the official one can't be (not configured, or blocked). */
function GooglePlaceholder({ text, note }: { text: GoogleText; note: string }) {
  return (
    <div>
      <button type="button" disabled aria-describedby="google-note"
        className="flex h-10 w-full cursor-not-allowed items-center justify-center gap-3 rounded-lg border border-line bg-surface text-sm font-medium text-ink/60">
        <GoogleLogo className="h-[18px] w-[18px] opacity-60" /> {LABELS[text]}
      </button>
      <p id="google-note" className="mt-1.5 text-center text-xs text-muted">{note}</p>
    </div>
  );
}

/**
 * "Sign in with Google". Uses Google's official button (Google's branding rules require it, and the ID token it
 * returns is verified by our server), sized to the form's full width and re-rendered when the width changes.
 */
export function GoogleButton({ clientId, loading, onCredential, text = "continue_with", highlight }: {
  clientId: string | null; loading?: boolean; onCredential: (credential: string) => void; text?: GoogleText; highlight?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const host = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const cb = useRef(onCredential);
  cb.current = onCredential;

  useEffect(() => {
    if (!clientId) return;
    let alive = true;
    let lastWidth = 0;
    let ro: ResizeObserver | undefined;
    const draw = () => {
      if (!alive || !host.current || !box.current || !window.google) return;
      const width = Math.round(Math.max(200, Math.min(400, box.current.clientWidth || 360)));
      if (width === lastWidth) return;
      lastWidth = width;
      host.current.innerHTML = "";
      window.google.accounts.id.renderButton(host.current, {
        type: "standard", theme: "outline", size: "large", shape: "rectangular", text, logo_alignment: "center", width,
      });
      setState("ready");
    };
    loadGoogle()
      .then(() => {
        if (!alive || !window.google) return;
        window.google.accounts.id.initialize({ client_id: clientId, callback: (r) => cb.current(r.credential), ux_mode: "popup", auto_select: false });
        draw();
        if (typeof ResizeObserver !== "undefined" && box.current) {
          ro = new ResizeObserver(() => draw());
          ro.observe(box.current);
        }
      })
      .catch(() => alive && setState("failed"));
    return () => {
      alive = false;
      ro?.disconnect();
    };
  }, [clientId, text]);

  if (loading) return <Skeleton className="h-10 w-full rounded-lg" />;
  if (!clientId) return <GooglePlaceholder text={text} note="Google sign-in isn't set up on this server yet — use your email below." />;
  if (state === "failed") return <GooglePlaceholder text={text} note="Google sign-in couldn't load (a blocker or network issue). Use your email below." />;
  return (
    <div ref={box} className={cx("relative w-full rounded-lg transition-shadow", highlight && "ring-2 ring-accent ring-offset-2 ring-offset-surface")}>
      {state === "loading" && <Skeleton className="absolute inset-0 h-10 rounded-lg" />}
      <div ref={host} className="flex min-h-10 w-full justify-center [color-scheme:light]" />
    </div>
  );
}
