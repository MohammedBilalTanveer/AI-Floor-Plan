import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, session } from "./api";
import { clearDraft } from "./requirements";
import type { AuthResult, User } from "./types";

type Status = "loading" | "authenticated" | "anonymous";

interface AuthState {
  status: Status;
  user: User | null;
  signup: (name: string, email: string, password: string) => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  loginWithGoogle: (credential: string) => Promise<void>;
  logout: (everywhere?: boolean) => Promise<void>;
}

const AuthCtx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [user, setUser] = useState<User | null>(null);
  // set by any sign-in: the page-load session restore (which can take a retry) must not undo it afterwards
  const signedIn = useRef(false);

  const accept = useCallback((r: AuthResult) => {
    signedIn.current = true;
    session.set(r.access_token);
    setUser(r.user);
    setStatus("authenticated");
  }, []);

  const drop = useCallback(() => {
    session.set(null);
    setUser(null);
    setStatus("anonymous");
  }, []);

  // restore the session from the httpOnly refresh cookie on page load
  useEffect(() => {
    let alive = true;
    session.refresh().then((r) => {
      if (!alive || signedIn.current) return;
      if (r) accept(r);
      else drop();
    });
    session.onLost(drop);
    return () => {
      alive = false;
      session.onLost(null);
    };
  }, [accept, drop]);

  const value = useMemo<AuthState>(() => ({
    status,
    user,
    signup: async (name, email, password) => accept(await api.signup(name, email, password)),
    login: async (email, password) => accept(await api.login(email, password)),
    loginWithGoogle: async (credential) => accept(await api.google(credential)),
    logout: async (everywhere = false) => {
      try {
        if (everywhere) await api.logoutAll();
        else await api.logout();
      } finally {
        clearDraft(); // do not leave a half-filled brief on a shared computer
        drop();
      }
    },
  }), [status, user, accept, drop]);

  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(AuthCtx);
  if (!v) throw new Error("useAuth must be used inside <AuthProvider>");
  return v;
}
