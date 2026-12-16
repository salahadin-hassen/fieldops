import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WorkOrder } from "../api/types";
import { mockApi, renderInOrg } from "../test/utils";
import { WorkOrderDetailPage } from "./WorkOrderDetail";

afterEach(() => vi.unstubAllGlobals());

const base: WorkOrder = {
  id: "wo-1", reference: "WO-1001", number: 1001, title: "AC not cooling", status: "assigned", status_display: "Assigned",
  priority: "high", customer_name: "Jane Doe", location_summary: "1 Main St, Springfield",
  technician: { id: "t-1", full_name: "Alex Rivera", role: "technician" },
  scheduled_start: "2030-01-01T09:00:00Z", scheduled_end: "2030-01-01T11:00:00Z", is_overdue: false,
  created_at: "2029-12-30T09:00:00Z", description: "Warm air", service_request: { id: "sr-1", reference: "SR-1001" },
  estimate: null, customer: { id: "c-1", name: "Jane Doe", company_name: "", phone: "5550102000" },
  location: { id: "l-1", label: "Home", one_line: "1 Main St, Springfield", access_notes: "Side gate" },
  started_at: null, submitted_at: null, completed_at: null, completion_notes: "", cancel_reason: "",
  labor_entries: [], material_entries: [], notes: [], transitions: [], allowed_actions: [], can_record_work: false,
  can_add_note: true, invoice: null,
};

const at = { path: "/o/acme/work-orders/wo-1", pattern: "/o/:slug/work-orders/:id" };

describe("work order page", () => {
  it("offers a technician exactly the actions the server allows", async () => {
    mockApi({ "GET orgs/acme/work-orders/wo-1/": { body: { ...base, allowed_actions: ["start"] } } });
    renderInOrg(<WorkOrderDetailPage />, { role: "technician", ...at });
    expect(await screen.findByRole("button", { name: "Start job" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve work" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Dispatch" })).not.toBeInTheDocument();
    expect(screen.queryByText("Estimate")).not.toBeInTheDocument();
    expect(screen.getByText("Side gate")).toBeInTheDocument();
  });

  it("shows dispatch controls to a manager when scheduling is allowed", async () => {
    mockApi({
      "GET orgs/acme/work-orders/wo-1/": { body: { ...base, status: "scheduled", technician: null, allowed_actions: ["schedule", "assign", "cancel"] } },
      "GET orgs/acme/members/?role=technician&active=true&page_size=100": {
        body: { count: 1, next: null, previous: null, results: [{ id: "t-1", role: "technician", is_active: true, user: { id: 1, email: "a@x", full_name: "Alex Rivera" }, created_at: "" }] },
      },
    });
    renderInOrg(<WorkOrderDetailPage />, { role: "manager", ...at });
    expect(await screen.findByRole("heading", { name: "Dispatch" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Assign" })).toBeDisabled();
    expect(await screen.findByRole("option", { name: "Alex Rivera" })).toBeInTheDocument();
  });

  it("requires a description before submitting for review, then sends it", async () => {
    const { calls } = mockApi({
      "GET orgs/acme/work-orders/wo-1/": { body: { ...base, status: "in_progress", allowed_actions: ["pause", "submit"] } },
      "POST orgs/acme/work-orders/wo-1/submit/": { body: { ...base, status: "awaiting_review", status_display: "Awaiting review" } },
    });
    renderInOrg(<WorkOrderDetailPage />, { role: "technician", ...at });
    await userEvent.click(await screen.findByRole("button", { name: "Submit for review" }));
    const dialog = screen.getByRole("dialog", { hidden: true });
    const confirm = within(dialog).getByRole("button", { name: "Submit for review", hidden: true });
    expect(confirm).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Describe the work done"), "Replaced capacitor");
    await userEvent.click(confirm);
    expect(calls.find((c) => c.path.endsWith("/submit/"))?.body).toEqual({ completion_notes: "Replaced capacitor" });
  });

  it("explains a schedule conflict and links to the clashing job", async () => {
    mockApi({
      "GET orgs/acme/work-orders/wo-1/": { body: { ...base, status: "scheduled", technician: null, allowed_actions: ["schedule", "assign"] } },
      "GET orgs/acme/members/?role=technician&active=true&page_size=100": {
        body: { count: 1, next: null, previous: null, results: [{ id: "t-1", role: "technician", is_active: true, user: { id: 1, email: "a@x", full_name: "Alex Rivera" }, created_at: "" }] },
      },
      "POST orgs/acme/work-orders/wo-1/assign/": {
        status: 409,
        body: { error: { code: "schedule_conflict", message: "The technician is already booked on WO-1002.", fields: {}, conflicting_work_order: { id: "wo-2", reference: "WO-1002" } } },
      },
    });
    renderInOrg(<WorkOrderDetailPage />, { role: "manager", ...at });
    await screen.findByRole("option", { name: "Alex Rivera" });
    await userEvent.selectOptions(screen.getByLabelText("Technician"), "t-1");
    await userEvent.click(screen.getByRole("button", { name: "Assign" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already booked on WO-1002");
    expect(screen.getByRole("link", { name: "View WO-1002" })).toHaveAttribute("href", "/o/acme/work-orders/wo-2");
  });

  it("shows a not-found message instead of a broken page", async () => {
    mockApi({ "GET orgs/acme/work-orders/wo-1/": { status: 404, body: { error: { code: "not_found", message: "Not found.", fields: {} } } } });
    renderInOrg(<WorkOrderDetailPage />, { role: "technician", ...at });
    expect(await screen.findByRole("alert")).toHaveTextContent("doesn't exist, or you don't have access");
  });

  it("bills completed work and offers Close only once the invoice is paid", async () => {
    const completed = { ...base, status: "completed" as const, status_display: "Completed", allowed_actions: ["close" as const] };
    mockApi({ "GET orgs/acme/work-orders/wo-1/": { body: completed } });
    const view = renderInOrg(<WorkOrderDetailPage />, at);
    expect(await screen.findByRole("button", { name: "Create invoice" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Close job" })).not.toBeInTheDocument();
    view.unmount();

    mockApi({ "GET orgs/acme/work-orders/wo-1/": { body: { ...completed, invoice: { id: "i-1", reference: "INV-1001", status: "paid" } } } });
    renderInOrg(<WorkOrderDetailPage />, at);
    expect(await screen.findByRole("button", { name: "Close job" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "INV-1001" })).toHaveAttribute("href", "/o/acme/invoices/i-1");
  });
});
