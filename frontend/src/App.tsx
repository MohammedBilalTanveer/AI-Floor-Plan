import { createBrowserRouter, Link, RouterProvider } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { ServerWakeGate } from "./components/layout/ServerWakeGate";
import { buttonCls, EmptyState, ToastProvider } from "./components/ui";
import { AuthProvider } from "./lib/auth";
import { LoginPage, RequireAuth, SignupPage } from "./features/auth/AuthPages";
import { Plan3DPage } from "./features/editor/Plan3DPage";
import { WorkspacePage } from "./features/editor/WorkspacePage";
import { ComparePage } from "./features/generation/ComparePage";
import { GenerationStatusPage } from "./features/generation/GenerationStatusPage";
import { LandingPage } from "./features/landing/LandingPage";
import { DashboardPage } from "./features/projects/DashboardPage";
import { CreatePlanPage } from "./features/requirements/CreatePlanPage";
import { QuickPlanPage } from "./features/requirements/QuickPlanPage";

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
      { path: "/plans/:planId/3d", element: <RequireAuth><Plan3DPage /></RequireAuth> },
      { path: "/demo", element: <WorkspacePage demoMode /> },
      { path: "/demo/3d", element: <Plan3DPage demoMode /> },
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
