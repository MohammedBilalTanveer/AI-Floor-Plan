import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LoginPage, passwordChecks, RequireAuth, SignupPage } from "../features/auth/AuthPages";
import { AuthProvider } from "../lib/auth";

const USER = { id: "u1", name: "Asha Rao", email: "asha@example.com", avatar_url: null, providers: ["password"], email_verified: false, created_at: "2026-10-19T00:00:00Z" };

function json(status: number, body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

/** Fake backend: no session cookie until a successful login. */
function mockApi() {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
    calls.push({ url, init });
    if (url.endsWith("/auth/refresh")) return json(401, { error: { code: "SESSION_INVALID", message: "Please sign in." } });
    if (url.endsWith("/capabilities")) return json(200, { auth: { providers: ["password"], google_client_id: null, otp: false } });
    if (url.endsWith("/auth/login")) {
      const body = JSON.parse(String(init?.body));
      if (body.email === "ravi@gmail.com")
        return json(401, { error: { code: "USE_GOOGLE_SIGN_IN", message: "Google only", fields: ["email"], suggestion: "Use Google" } });
      if (body.email !== "asha@example.com")
        return json(401, { error: { code: "ACCOUNT_NOT_FOUND", message: "No account is registered with this email address.", fields: ["email"] } });
      return body.password === "Plan2026x"
        ? json(200, { access_token: "tok", token_type: "bearer", expires_in: 900, user: USER })
        : json(401, { error: { code: "INVALID_CREDENTIALS", message: "Incorrect password.", fields: ["password"],
            details: { attempts_left: 2 }, suggestion: "2 attempts left before sign-in is paused for 15 minutes." } });
    }
    if (url.endsWith("/auth/signup"))
      return json(409, { error: { code: "EMAIL_TAKEN", message: "An account with this email already exists.", fields: ["email"] } });
    return json(404, { error: { code: "NOT_FOUND", message: "x" } });
  }));
  return calls;
}

function renderAt(path: string) {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/projects" element={<RequireAuth><p>My projects page</p></RequireAuth>} />
        </Routes>
      </MemoryRouter>
    </AuthProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

// Each step waits for a reply and a re-render of a page that also draws a large plan picture: well within a second on
// a laptop, but on a busy CI runner (every test file running at once) one second was not always enough.
const WAIT = { timeout: 5000 };

describe("password rules", () => {
  it("mirror the server policy", () => {
    expect(passwordChecks("Plan2026x", "asha@example.com").every((c) => c.ok)).toBe(true);
    expect(passwordChecks("short1").some((c) => !c.ok)).toBe(true);
    expect(passwordChecks("onlyletters").some((c) => !c.ok)).toBe(true);
    expect(passwordChecks("asha12345", "asha@example.com").some((c) => !c.ok)).toBe(true);
  });
});

describe("auth flow", { timeout: 20_000 }, () => {
  it("redirects anonymous users from protected pages to sign-in", async () => {
    mockApi();
    renderAt("/projects");
    expect(await screen.findByRole("heading", { name: "Welcome back" }, WAIT)).toBeInTheDocument();
    expect(screen.queryByText("My projects page")).not.toBeInTheDocument();
  });

  it("validates the form, shows server errors and signs in", async () => {
    const calls = mockApi();
    renderAt("/login?next=/projects");
    await screen.findByRole("heading", { name: "Welcome back" }, WAIT);
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your email", undefined, WAIT)).toBeInTheDocument();

    // not registered: says so, and offers sign-up with the email carried over
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "new@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Plan2026x" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("This email isn't registered", undefined, WAIT)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Create account" }).getAttribute("href")).toBe("/signup?email=new%40example.com&next=%2Fprojects");

    // Google-only account
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "ravi@gmail.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Plan2026x" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("This email signs in with Google", undefined, WAIT)).toBeInTheDocument();

    // wrong password: says which field and how many tries are left
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "asha@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong-one-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Incorrect password", undefined, WAIT)).toBeInTheDocument();
    expect(screen.getByText(/2 attempts left/)).toBeInTheDocument();
    expect(screen.getByLabelText("Password").getAttribute("aria-invalid")).toBe("true");

    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Plan2026x" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("My projects page", undefined, WAIT)).toBeInTheDocument();
    // the session cookie is sent with same-origin credentials; no token is persisted to storage
    const login = calls.find((c) => c.url.endsWith("/auth/login"))!;
    expect(login.init?.credentials).toBe("same-origin");
    expect(JSON.stringify(localStorage)).not.toContain("tok");
  });

  it("checks sign-up fields before calling the server", async () => {
    const calls = mockApi();
    renderAt("/signup");
    await screen.findByRole("heading", { name: "Create your account" }, WAIT);
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "short" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(screen.getByText("Enter your name")).toBeInTheDocument(), WAIT);
    expect(screen.getByText("Choose a stronger password")).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/auth/signup"))).toBe(false);
  });

  it("tells a registered user to sign in instead of signing up again", async () => {
    mockApi();
    renderAt("/signup?email=asha@example.com");
    await screen.findByRole("heading", { name: "Create your account" }, WAIT);
    expect((screen.getByLabelText("Email") as HTMLInputElement).value).toBe("asha@example.com");
    fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Asha" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Plan2026x" } });
    fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "Plan2026x" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("This email already has an account", undefined, WAIT)).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: "Sign in" }).map((a) => a.getAttribute("href"));
    expect(links).toContain("/login?email=asha%40example.com");
  });

  it("always shows a Google option, explaining when it isn't set up", async () => {
    mockApi();
    renderAt("/login");
    expect(await screen.findByText(/Google sign-in isn't set up on this server yet/, undefined, WAIT)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sign in with Google/ })).toBeDisabled();
  });
});

describe("session restore", () => {
  it("never signs you out when the page-load check answers after you signed in", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.endsWith("/auth/refresh")) {
        // a slow "no session" answer that arrives after the sign-in below
        return new Promise((resolve) => setTimeout(() => resolve(json(401, { error: { code: "SESSION_INVALID", message: "Please sign in." } })), 300));
      }
      if (url.endsWith("/capabilities")) return json(200, { auth: { providers: ["password"], google_client_id: null, otp: false } });
      if (url.endsWith("/auth/login")) return json(200, { access_token: "tok", token_type: "bearer", expires_in: 900, user: USER });
      return json(404, { error: { code: "NOT_FOUND", message: "x" } });
    }));
    renderAt("/login?next=%2Fprojects");
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "asha@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Plan2026x" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("My projects page", undefined, WAIT)).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 1200)); // let the slow check (and its retry) finish
    expect(screen.getByText("My projects page")).toBeInTheDocument();
  });
});
