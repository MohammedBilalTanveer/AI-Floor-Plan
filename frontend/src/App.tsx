import { lazy, Suspense, type ReactNode } from "react";
import { createBrowserRouter, Link, RouterProvider } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { ServerWakeGate } from "./components/layout/ServerWakeGate";
import { buttonCls, EmptyState, Spinner, ToastProvider } from "./components/ui";
import { AuthProvider } from "./lib/auth";
import { LoginPage, RequireAuth, SignupPage } from "./features/auth/AuthPages";
import { WorkspacePage } from "./features/editor/WorkspacePage";
import { ComparePage } from "./features/generation/ComparePage";
import { GenerationStatusPage } from "./features/generation/GenerationStatusPage";
import { LandingPage } from "./features/landing/LandingPage";
import { DashboardPage } from "./features/projects/DashboardPage";
import { CreatePlanPage } from "./features/requirements/CreatePlanPage";
import { QuickPlanPage } from "./features/requirements/QuickPlanPage";

// the 3D workspace carries three.js and the design tools: loaded when it is opened, not with every page
const Plan3DPage = lazy(() => import("./features/editor/Plan3DPage").then((m) => ({ default: m.Plan3DPage })));

function Loading3D({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<div className="flex h-[60vh] items-center justify-center gap-2 text-sm text-muted"><Spinner className="h-4 w-4" />Opening the 3D workspace…</div>}>
      {children}
    </Suspense>
  );
}

function NotFound() {
  return (
    <div className="mx-auto max-w-2xl px-4 py-20">
      <EmptyState title="Page not found" action={<Link className={buttonCls("secondary")} to="/">Go home</Link>} />
    </div>
  );
}

const router = createBrowserRouter([
  {
    element: <AppShell />,
    errorElement: <NotFound />,
    children: [
      { path: "/", element: <LandingPage /> },
      { path: "/login", element: <LoginPage /> },
      { path: "/signup", element: <SignupPage /> },
      { path: "/projects", element: <RequireAuth><DashboardPage /></RequireAuth> },
      { path: "/new", element: <RequireAuth><QuickPlanPage /></RequireAuth> },
      { path: "/new/advanced", element: <RequireAuth><CreatePlanPage /></RequireAuth> },
      { path: "/jobs/:jobId", element: <RequireAuth><GenerationStatusPage /></RequireAuth> },
      { path: "/jobs/:jobId/compare", element: <RequireAuth><ComparePage /></RequireAuth> },
      { path: "/plans/:planId", element: <RequireAuth><WorkspacePage /></RequireAuth> },
      { path: "/plans/:planId/3d", element: <RequireAuth><Loading3D><Plan3DPage /></Loading3D></RequireAuth> },
      { path: "/demo", element: <WorkspacePage demoMode /> },
      { path: "/demo/3d", element: <Loading3D><Plan3DPage demoMode /></Loading3D> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

export default function App() {
  return (
    <ServerWakeGate>
      <AuthProvider>
        <ToastProvider>
          <RouterProvider router={router} />
        </ToastProvider>
      </AuthProvider>
    </ServerWakeGate>
  );
}
