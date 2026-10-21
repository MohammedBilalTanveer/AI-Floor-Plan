import { useEffect, useRef, useState } from "react";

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

/** Official Google Identity Services button. The ID token it returns is verified by our server. */
export function GoogleButton({ clientId, onCredential, text = "continue_with" }: {
  clientId: string; onCredential: (credential: string) => void; text?: "signin_with" | "signup_with" | "continue_with";
}) {
  const host = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  const cb = useRef(onCredential);
  cb.current = onCredential;

  useEffect(() => {
    let alive = true;
    loadGoogle()
      .then(() => {
        if (!alive || !host.current || !window.google) return;
        window.google.accounts.id.initialize({ client_id: clientId, callback: (r) => cb.current(r.credential), ux_mode: "popup", auto_select: false });
        window.google.accounts.id.renderButton(host.current, {
          theme: "outline", size: "large", shape: "rectangular", text, logo_alignment: "left",
          width: Math.min(400, host.current.clientWidth || 360),
        });
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [clientId, text]);

  if (failed) return <p className="text-center text-xs text-muted">Google sign-in is unavailable right now. Use email instead.</p>;
  return <div ref={host} className="flex min-h-[44px] w-full justify-center" />;
}
