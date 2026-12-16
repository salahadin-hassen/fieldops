import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Component, type ComponentType, lazy, type ReactNode, Suspense } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";
import { ApiError } from "./api/client";
import { HomeRedirect, ManagerOnly, OrgRoute } from "./features/AppShell";
import { Loading } from "./components/ui/States";
import { LoginPage } from "./pages/Login";

/** Route-level code splitting: each screen is its own chunk, loaded on first visit. */
function page<K extends string>(load: () => Promise<Record<K, ComponentType>>, name: K) {
  return lazy(() => load().then((module) => ({ default: module[name] })));
}
const ActivityPage = page(() => import("./pages/Activity"), "ActivityPage");
const CustomerDetailPage = page(() => import("./pages/Customers"), "CustomerDetailPage");
const CustomersPage = page(() => import("./pages/Customers"), "CustomersPage");
const NewCustomerPage = page(() => import("./pages/Customers"), "NewCustomerPage");
const EstimatePage = page(() => import("./pages/Estimate"), "EstimatePage");
const InvitePage = page(() => import("./pages/Invite"), "InvitePage");
const InvoiceDetailPage = page(() => import("./pages/Invoices"), "InvoiceDetailPage");
const InvoicesPage = page(() => import("./pages/Invoices"), "InvoicesPage");
const MyJobsPage = page(() => import("./pages/MyJobs"), "MyJobsPage");
const NotificationsPage = page(() => import("./pages/Notifications"), "NotificationsPage");
const OrgPickerPage = page(() => import("./pages/OrgPicker"), "OrgPickerPage");
const OverviewPage = page(() => import("./pages/Overview"), "OverviewPage");
const NewRequestPage = page(() => import("./pages/Requests"), "NewRequestPage");
const RequestDetailPage = page(() => import("./pages/Requests"), "RequestDetailPage");
const RequestsPage = page(() => import("./pages/Requests"), "RequestsPage");
const SchedulePage = page(() => import("./pages/Schedule"), "SchedulePage");
const SignupPage = page(() => import("./pages/Signup"), "SignupPage");
const TeamPage = page(() => import("./pages/Team"), "TeamPage");
const WorkOrderDetailPage = page(() => import("./pages/WorkOrderDetail"), "WorkOrderDetailPage");
const WorkOrdersPage = page(() => import("./pages/WorkOrders"), "WorkOrdersPage");

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // Don't retry what will fail the same way again (permissions, missing records, validation).
        retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
        refetchOnWindowFocus: true,
      },
    },
  });
}

const m = (node: ReactNode) => <ManagerOnly>{node}</ManagerOnly>;

const router = createBrowserRouter([
  { path: "/", element: <HomeRedirect /> },
  { path: "/login", element: <LoginPage /> },
  { path: "/signup", element: <SignupPage /> },
  { path: "/orgs", element: <OrgPickerPage /> },
  { path: "/invite/:token", element: <InvitePage /> },
  {
    path: "/o/:slug",
    element: <OrgRoute />,
    children: [
      { index: true, element: m(<OverviewPage />) },
      { path: "customers", element: m(<CustomersPage />) },
      { path: "customers/new", element: m(<NewCustomerPage />) },
      { path: "customers/:id", element: m(<CustomerDetailPage />) },
      { path: "requests", element: m(<RequestsPage />) },
      { path: "requests/new", element: m(<NewRequestPage />) },
      { path: "requests/:id", element: m(<RequestDetailPage />) },
      { path: "estimates/:id", element: m(<EstimatePage />) },
      { path: "work-orders", element: m(<WorkOrdersPage />) },
      { path: "work-orders/:id", element: <WorkOrderDetailPage /> },
      { path: "schedule", element: m(<SchedulePage />) },
      { path: "invoices", element: m(<InvoicesPage />) },
      { path: "invoices/:id", element: m(<InvoiceDetailPage />) },
      { path: "notifications", element: m(<NotificationsPage />) },
      { path: "my-jobs", element: <MyJobsPage /> },
      { path: "activity", element: m(<ActivityPage />) },
      { path: "team", element: m(<TeamPage />) },
    ],
  },
  { path: "*", element: <NotFound /> },
]);

function NotFound() {
  return (
    <div className="mx-auto max-w-md p-10">
      <h1 className="font-display text-3xl font-semibold">Page not found</h1>
      <p className="mt-2 text-steel">Check the address, or <a className="font-semibold underline" href="/">go to your dashboard</a>.</p>
    </div>
  );
}

class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="mx-auto max-w-md p-10">
        <h1 className="font-display text-3xl font-semibold">This screen failed to load</h1>
        <p className="mt-2 text-steel">Your data is safe: nothing was changed. Reload the page to try again.</p>
        <button type="button" className="mt-4 font-semibold underline" onClick={() => location.reload()}>Reload</button>
      </div>
    );
  }
}

const queryClient = makeQueryClient();

export function App() {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <Suspense fallback={<Loading />}>
          <RouterProvider router={router} />
        </Suspense>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
