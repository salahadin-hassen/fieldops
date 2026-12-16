import type { WorkOrderAction, WorkOrderStatus } from "../api/types";

/** Labels and input needs for each server action. *Which* actions are offered comes from the
 * server's allowed_actions; this file only decides how to present them. */
export const ACTION_META: Record<
  Exclude<WorkOrderAction, "schedule" | "assign" | "unassign">,
  { label: string; needs?: "reason" | "completion_notes"; tone: "primary" | "secondary" | "danger"; confirm?: string }
> = {
  start: { label: "Start job", tone: "primary" },
  pause: { label: "Put on hold", tone: "secondary", needs: "reason", confirm: "What is the job waiting for?" },
  resume: { label: "Resume job", tone: "primary" },
  submit: { label: "Submit for review", tone: "primary", needs: "completion_notes", confirm: "Describe the work done" },
  request_rework: { label: "Send back for rework", tone: "secondary", needs: "reason", confirm: "What needs to be redone?" },
  approve: { label: "Approve work", tone: "primary" },
  close: { label: "Close job", tone: "secondary" },
  cancel: { label: "Cancel work order", tone: "danger", needs: "reason", confirm: "Why is this work order cancelled?" },
};

/** The happy path, used to draw the lifecycle rail. */
export const LIFECYCLE: { status: WorkOrderStatus; label: string }[] = [
  { status: "draft", label: "Draft" },
  { status: "scheduled", label: "Scheduled" },
  { status: "assigned", label: "Assigned" },
  { status: "in_progress", label: "In progress" },
  { status: "awaiting_review", label: "Review" },
  { status: "completed", label: "Completed" },
  { status: "closed", label: "Closed" },
];

export function lifecycleIndex(status: WorkOrderStatus) {
  if (status === "on_hold") return 3;
  return LIFECYCLE.findIndex((s) => s.status === status);
}
