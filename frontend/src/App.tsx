import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Component, type ReactNode } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";
import { ApiError } from "./api/client";
import { HomeRedirect, ManagerOnly, OrgRoute } from "./features/AppShell";
import { ActivityPage } from "./pages/Activity";
import { CustomerDetailPage, CustomersPage, NewCustomerPage } from "./pages/Customers";
import { EstimatePage } from "./pages/Estimate";
import { InvoiceDetailPage, InvoicesPage } from "./pages/Invoices";
import { LoginPage } from "./pages/Login";
import { MyJobsPage } from "./pages/MyJobs";
import { NotificationsPage } from "./pages/Notifications";
import { OrgPickerPage } from "./pages/OrgPicker";
import { OverviewPage } from "./pages/Overview";
import { NewRequestPage, RequestDetailPage, RequestsPage } from "./pages/Requests";
import { SchedulePage } from "./pages/Schedule";
import { SignupPage } from "./pages/Signup";
import { TeamPage } from "./pages/Team";
import { WorkOrderDetailPage } from "./pages/WorkOrderDetail";
import { WorkOrdersPage } from "./pages/WorkOrders";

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
        <RouterProvider router={router} />
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
