import { FolderOpen, LogOut, MonitorX, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../lib/auth";
import { buttonCls, cx } from "../ui";

export function LogoMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="7" fill="rgb(15 118 110)" />
      <path d="M8 8h16v16H8z" fill="none" stroke="#fff" strokeWidth="2.4" />
      <path d="M8 17h9v7M17 8v5" fill="none" stroke="#fff" strokeWidth="2.4" />
    </svg>
  );
}

export function Logo({ className }: { className?: string }) {
  return (
    <Link to="/" className={cx("flex items-center gap-2.5", className)} aria-label="Planwright home">
      <LogoMark />
      <span className="leading-tight">
        <span className="block font-display text-[17px] font-semibold tracking-tight">Planwright</span>
        <span className="block text-[11px] text-muted">AI floor plan generator</span>
      </span>
    </Link>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  if (!user) return null;
  const initials = user.name.split(/\s+/).map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  const signOut = async (everywhere: boolean) => {
    setOpen(false);
    await logout(everywhere).catch(() => undefined);
    nav("/", { replace: true });
  };
  return (
    <div ref={ref} className="relative ml-2">
      <button onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open} aria-label={`Account: ${user.name}`}
        className="flex h-9 w-9 items-center justify-center overflow-hidden rounded-full bg-accent-soft text-[13px] font-semibold text-accent-ink ring-1 ring-line hover:ring-accent">
        {user.avatar_url ? <img src={user.avatar_url} alt="" className="h-full w-full object-cover" referrerPolicy="no-referrer" /> : initials}
      </button>
      {open && (
        <div role="menu" className="absolute right-0 mt-2 w-64 rounded-xl border border-line bg-surface py-1 shadow-pop">
          <div className="border-b border-line px-4 py-3">
            <p className="truncate text-sm font-medium">{user.name}</p>
            <p className="truncate text-xs text-muted">{user.email}</p>
            <p className="mt-1 text-[11px] text-muted">
              Signed in with {user.providers.map((p) => (p === "google" ? "Google" : "email & password")).join(" + ")}
            </p>
          </div>
          <Link role="menuitem" to="/projects" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-2 text-sm hover:bg-sunken">
            <FolderOpen className="h-4 w-4 text-muted" /> My projects
          </Link>
          <button role="menuitem" onClick={() => signOut(false)} className="flex w-full items-center gap-2 px-4 py-2 text-left text-sm hover:bg-sunken">
            <LogOut className="h-4 w-4 text-muted" /> Sign out
          </button>
          <button role="menuitem" onClick={() => signOut(true)} className="flex w-full items-center gap-2 px-4 py-2 text-left text-sm text-bad hover:bg-bad/5">
            <MonitorX className="h-4 w-4" /> Sign out of all devices
          </button>
        </div>
      )}
    </div>
  );
}

export function AppShell() {
  const loc = useLocation();
  const { status, user } = useAuth();
  const isLanding = loc.pathname === "/";
  return (
    <div className="flex min-h-full flex-col">
      <header className={cx("sticky top-0 z-40 border-b", isLanding ? "border-transparent bg-canvas/85" : "border-line bg-surface/90", "backdrop-blur")}>
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
          <Logo />
          <nav className="flex items-center gap-1 text-sm" aria-label="Main">
            {isLanding && (
              <>
                <a href="#how" className="hidden rounded-md px-3 py-2 text-muted hover:text-ink md:block">How it works</a>
                <a href="#features" className="hidden rounded-md px-3 py-2 text-muted hover:text-ink md:block">Features</a>
                <a href="#limits" className="hidden rounded-md px-3 py-2 text-muted hover:text-ink lg:block">Limits</a>
              </>
            )}
            {status === "authenticated" && user ? (
              <>
                <NavLink to="/projects" className={({ isActive }) => cx("flex items-center gap-1.5 rounded-md px-3 py-2",
                  isActive ? "text-ink" : "text-muted hover:text-ink")}>
                  <FolderOpen className="h-4 w-4" aria-hidden /> <span className="hidden sm:inline">Projects</span>
                </NavLink>
                <Link to="/new" className={buttonCls("primary", "sm", "ml-1")}>
                  <Plus className="h-4 w-4" aria-hidden /> <span className="hidden sm:inline">Create plan</span>
                </Link>
                <UserMenu />
              </>
            ) : status === "anonymous" ? (
              <>
                <Link to="/login" className="rounded-md px-3 py-2 text-muted hover:text-ink">Sign in</Link>
                <Link to="/signup" className={buttonCls("primary", "sm", "ml-1")}>Get started</Link>
              </>
            ) : null}
          </nav>
        </div>
      </header>
      <main className="flex-1">
        <Outlet />
      </main>
    </div>
  );
}

export function Footer() {
  return (
    <footer className="border-t border-line bg-surface">
      <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-8 text-sm text-muted sm:px-6 md:flex-row md:items-center md:justify-between">
        <Logo />
        <p className="max-w-xl text-xs leading-relaxed">
          Planwright produces preliminary concept plans. They are not construction-ready, structurally designed or
          checked against local building rules. A qualified architect or engineer must review any plan before
          construction or submission.
        </p>
      </div>
    </footer>
  );
}
