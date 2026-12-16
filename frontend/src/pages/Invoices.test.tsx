import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Invoice } from "../api/types";
import { mockApi, renderInOrg } from "../test/utils";
import { InvoiceDetailPage } from "./Invoices";

afterEach(() => vi.unstubAllGlobals());

const totals = { labor: "170.00", materials: "24.50", subtotal: "194.50", discount: "0.00", tax: "0.00", total: "194.50", paid: "0.00", balance: "194.50" };
const issued: Invoice = {
  id: "i-1", reference: "INV-1001", number: 1001, status: "issued", status_display: "Issued",
  work_order: { id: "wo-1", reference: "WO-1001", title: "AC not cooling", status: "completed" }, customer: { id: "c-1", name: "Jane Doe" },
  due_date: "2030-01-15", issued_at: "2030-01-01T10:00:00Z", totals, is_overdue: false, created_at: "2030-01-01T09:00:00Z",
  tax_rate: "0.00", discount: "0.00", notes: "", bill_to_name: "Jane Doe", bill_to_address: "1 Main St, Springfield",
  bill_to_email: "", paid_at: null, void_reason: "",
  lines: [{ id: "l-1", position: 0, kind: "labor", description: "Diagnose", quantity: "2", unit_price: "85.00", total: "170.00" }],
  payments: [],
};
const at = { path: "/o/acme/invoices/i-1", pattern: "/o/:slug/invoices/:id" };

describe("invoice page", () => {
  it("shows the frozen bill-to and balance, with no line editing once issued", async () => {
    mockApi({ "GET orgs/acme/invoices/i-1/": { body: issued } });
    renderInOrg(<InvoiceDetailPage />, at);
    expect(await screen.findByText("1 Main St, Springfield")).toBeInTheDocument();
    expect(screen.getByText("Balance due").nextSibling).toHaveTextContent("$194.50");
    expect(screen.queryByRole("button", { name: "Add line" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Record payment" })).toBeInTheDocument();
  });

  it("reuses one Idempotency-Key when a payment is retried after a dropped connection", async () => {
    const keys: string[] = [];
    let attempt = 0;
    const paid = { ...issued, status: "paid", status_display: "Paid", totals: { ...totals, paid: "194.50", balance: "0.00" } };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "POST" && url.endsWith("/payments/")) {
        keys.push((init.headers as Record<string, string>)["Idempotency-Key"] ?? "");
        attempt += 1;
        if (attempt === 1) throw new TypeError("Failed to fetch"); // server may or may not have recorded it
        return new Response(JSON.stringify(paid), { status: 201, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify(issued), { status: 200, headers: { "Content-Type": "application/json" } });
    }));
    document.cookie = "csrftoken=test-token";
    renderInOrg(<InvoiceDetailPage />, at);
    await userEvent.click(await screen.findByRole("button", { name: "Record payment" }));
    expect(screen.getByText(/does not charge cards/)).toBeInTheDocument();
    const dialog = screen.getByText("Record a payment on INV-1001").closest("dialog") as HTMLElement;
    const submit = within(dialog).getByRole("button", { name: "Record payment", hidden: true });
    await userEvent.click(submit);
    expect(await screen.findByText(/Can't reach the server/)).toBeInTheDocument();
    await userEvent.click(submit);
    await waitFor(() => expect(screen.getByText("Balance due").nextSibling).toHaveTextContent("$0.00"));
    expect(keys).toHaveLength(2);
    expect(keys[0]).toMatch(/^[A-Za-z0-9_\-:.]{8,100}$/);
    expect(keys[1]).toBe(keys[0]);
  });

  it("lets a draft be edited and issued", async () => {
    const draft = { ...issued, status: "draft" as const, status_display: "Draft", issued_at: null };
    const { calls } = mockApi({
      "GET orgs/acme/invoices/i-1/": { body: draft },
      "POST orgs/acme/invoices/i-1/issue/": { body: issued },
    });
    renderInOrg(<InvoiceDetailPage />, at);
    expect(await screen.findByRole("button", { name: "Edit Diagnose" })).toBeInTheDocument();
    expect(screen.getByText(/copied from the customer record when you issue/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Issue invoice" }));
    expect(await screen.findByRole("button", { name: "Record payment" })).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "orgs/acme/invoices/i-1/issue/")).toBe(true);
  });

  it("keeps voided payments visible", async () => {
    mockApi({
      "GET orgs/acme/invoices/i-1/": {
        body: {
          ...issued,
          payments: [{
            id: "p-1", amount: "50.00", method: "check", reference: "1042", received_on: "2030-01-02",
            recorded_by: { id: "m-1", full_name: "Morgan Lee", role: "manager" }, created_at: "2030-01-02T10:00:00Z",
            voided_at: "2030-01-03T10:00:00Z", voided_by: { id: "m-1", full_name: "Morgan Lee", role: "manager" }, void_reason: "Check bounced",
          }],
        },
      },
    });
    renderInOrg(<InvoiceDetailPage />, at);
    expect(await screen.findByText(/Check bounced/)).toBeInTheDocument();
    expect(screen.getByText("$50.00")).toHaveClass("line-through");
  });
});
