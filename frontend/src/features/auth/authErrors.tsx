import { Link } from "react-router-dom";
import { Alert, buttonCls } from "../../components/ui";
import { ApiError } from "../../lib/api";

export type AuthField = "name" | "email" | "password" | "confirm";

/** What to tell the user about a failed sign-in / sign-up, in plain words, plus the most useful next step. */
export interface AuthProblem {
  tone: "bad" | "warn" | "info";
  title: string;
  body?: string;
  field?: AuthField;
  action?: "signup" | "signin" | "google";
}

export function describeAuthError(err: unknown, mode: "signin" | "signup"): AuthProblem {
  if (!(err instanceof ApiError)) {
    return { tone: "bad", title: mode === "signin" ? "Sign-in didn't work" : "Sign-up didn't work", body: "Please try again." };
  }
  const hint = err.suggestion ?? undefined;
  switch (err.code) {
    case "ACCOUNT_NOT_FOUND":
      return { tone: "warn", title: "This email isn't registered", field: "email", action: "signup",
        body: "We couldn't find an account for this email address. Check it for typos, or create a free account — it takes under a minute." };
    case "INVALID_CREDENTIALS":
      return { tone: "bad", title: "Incorrect password", field: "password", body: hint ?? "Check your password and try again." };
    case "USE_GOOGLE_SIGN_IN":
      return { tone: "info", title: "This email signs in with Google", action: "google",
        body: "You created this account with Google, so it has no password. Use “Continue with Google” above." };
    case "ACCOUNT_LOCKED":
      return { tone: "bad", title: "Sign-in paused for your security",
        body: `There were too many incorrect passwords for this account. ${hint ?? "Please try again later."}` };
    case "EMAIL_TAKEN":
      return { tone: "warn", title: "This email already has an account", field: "email", action: "signin",
        body: "Sign in instead. If you signed up with Google before, use “Continue with Google”." };
    case "WEAK_PASSWORD":
      return { tone: "bad", title: "Choose a stronger password", field: "password", body: err.message };
    case "INVALID_INPUT":
      return { tone: "bad", title: "Please check the details you entered", body: "Something in the form isn't valid yet." };
    case "RATE_LIMITED":
      return { tone: "warn", title: "Too many attempts", body: "Please wait a minute, then try again." };
    case "GOOGLE_AUTH_FAILED":
    case "PROVIDER_NOT_ENABLED":
      return { tone: "bad", title: err.message, body: hint ?? "Use your email and password instead." };
    case "AUTH_UNAVAILABLE":
      return { tone: "warn", title: "Accounts are temporarily unavailable",
        body: "Our sign-in service isn't responding right now. Please try again in a few minutes." };
    case "SERVER_WAKING":
    case "BACKEND_UNREACHABLE":
    case "TIMEOUT":
      return { tone: "warn", title: "Can't reach the server", body: "It may still be starting up. Please try again in a moment." };
    case "OFFLINE":
      return { tone: "warn", title: "You're offline", body: "Check your internet connection and try again." };
    default:
      return { tone: "bad", title: err.message || "Something went wrong", body: hint };
  }
}

export function AuthAlert({ problem, email, next, onGoogle }: {
  problem: AuthProblem; email: string; next: string | null; onGoogle?: () => void;
}) {
  const q = new URLSearchParams();
  if (email.trim()) q.set("email", email.trim());
  if (next) q.set("next", next);
  const qs = q.toString() ? `?${q.toString()}` : "";
  const action =
    problem.action === "signup" ? <Link to={`/signup${qs}`} className={buttonCls("secondary", "sm")}>Create account</Link>
    : problem.action === "signin" ? <Link to={`/login${qs}`} className={buttonCls("secondary", "sm")}>Sign in</Link>
    : problem.action === "google" && onGoogle ? (
      <button type="button" onClick={onGoogle} className={buttonCls("secondary", "sm")}>Show me</button>
    ) : undefined;
  return (
    <Alert tone={problem.tone} title={problem.title}>
      {problem.body}
      {action && <div className="mt-2.5">{action}</div>}
    </Alert>
  );
}
