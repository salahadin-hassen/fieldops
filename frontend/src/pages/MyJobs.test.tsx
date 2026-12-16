import { screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { WorkOrderListItem } from "../api/types";
import { mockApi, renderInOrg } from "../test/utils";
import { MyJobsPage } from "./MyJobs";

afterEach(() => vi.unstubAllGlobals());

const LIST = "GET orgs/acme/work-orders/?status=assigned%2Cin_progress%2Con_hold%2Cawaiting_review&page_size=100";
const job = (over: Partial<WorkOrderListItem>): WorkOrderListItem => ({
  id: "x", reference: "WO-1", number: 1, title: "Job", status: "assigned", status_display: "Assigned", priority: "normal",
  customer_name: "Jane", location_summary: "1 Main St", technician: null, scheduled_start: null, scheduled_end: null,
  is_overdue: false, created_at: "", ...over,
});

it("groups the technician's jobs by what to do next", async () => {
  const now = new Date();
  const later = new Date(now.getTime() + 3600_000);
  const nextWeek = new Date(now.getTime() + 7 * 86400_000);
  mockApi({
    "GET auth/me/": { body: { user: { id: 1, email: "a@x", full_name: "Alex Rivera" }, memberships: [] } },
    [LIST]: {
      body: {
        count: 3, next: null, previous: null,
        results: [
          job({ id: "1", reference: "WO-1", status: "in_progress", status_display: "In progress" }),
          job({ id: "2", reference: "WO-2", scheduled_start: later.toISOString(), scheduled_end: later.toISOString() }),
          job({ id: "3", reference: "WO-3", scheduled_start: nextWeek.toISOString(), scheduled_end: nextWeek.toISOString(), is_overdue: false }),
        ],
      },
    },
  });
  renderInOrg(<MyJobsPage />, { role: "technician", path: "/o/acme/my-jobs", pattern: "/o/:slug/my-jobs" });
  const now_ = await screen.findByRole("region", { name: "Working on now" });
  expect(now_).toHaveTextContent("WO-1");
  expect(screen.getByRole("region", { name: "Coming up" })).toHaveTextContent("WO-3");
});

it("tells a technician with no work what to expect", async () => {
  mockApi({
    "GET auth/me/": { body: { user: { id: 1, email: "a@x", full_name: "Alex Rivera" }, memberships: [] } },
    [LIST]: { body: { count: 0, next: null, previous: null, results: [] } },
  });
  renderInOrg(<MyJobsPage />, { role: "technician", path: "/o/acme/my-jobs", pattern: "/o/:slug/my-jobs" });
  expect(await screen.findByText("No jobs assigned to you")).toBeInTheDocument();
});
