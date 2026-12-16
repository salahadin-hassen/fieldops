import type { AuditEvent } from "../api/types";
import { formatDateTime } from "../lib/format";

const VERBS: Record<string, string> = {
  "service_request.created": "recorded the request",
  "service_request.updated": "edited the request",
  "service_request.cancelled": "cancelled the request",
  "estimate.created": "started an estimate",
  "estimate.submitted": "sent the estimate for approval",
  "estimate.withdrawn": "withdrew the estimate",
  "estimate.approved": "recorded the customer's approval",
  "estimate.rejected": "recorded the customer's rejection",
  "estimate.revised": "revised the estimate",
  "work_order.created": "created the work order",
  "work_order.schedule": "scheduled the work",
  "work_order.assign": "assigned a technician",
  "work_order.unassign": "removed the technician",
  "work_order.start": "started work",
  "work_order.pause": "put the job on hold",
  "work_order.resume": "resumed work",
  "work_order.submit": "submitted the work for review",
  "work_order.request_rework": "sent the job back for rework",
  "work_order.approve": "approved the completed work",
  "work_order.close": "closed the job",
  "work_order.cancel": "cancelled the work order",
  "work_order.labor_recorded": "recorded labor",
  "work_order.material_recorded": "recorded materials",
  "invoice.created": "drafted the invoice",
  "invoice.updated": "edited the invoice",
  "invoice.issued": "issued the invoice",
  "invoice.voided": "voided the invoice",
  "invoice.payment_recorded": "recorded a payment",
  "invoice.payment_voided": "voided a payment",
  "time_off.added": "added time off",
  "time_off.cancelled": "cancelled time off",
  "notification.retried": "retried a failed notification",
  "customer.created": "added the customer",
  "customer.updated": "updated the customer",
  "customer.location_added": "added a location",
  "customer.location_updated": "updated a location",
  "membership.added": "added a team member",
  "invitation.sent": "sent a team invitation",
  "invitation.resent": "resent a team invitation",
  "invitation.revoked": "revoked a team invitation",
  "membership.updated": "changed a team member",
  "organization.created": "created the organization",
  "organization.updated": "updated organization settings",
};

export function describe(event: AuditEvent) {
  return VERBS[event.action] ?? event.action.replace(/[._]/g, " ");
}

function detail(event: AuditEvent): string | null {
  const c = event.changes as Record<string, unknown>;
  if (typeof c.reason === "string" && c.reason) return `“${c.reason}”`;
  if (typeof c.technician === "string") return c.technician;
  if (typeof c.by === "string") return `${c.by}, by ${String(c.method).replace("_", " ")}`;
  if (typeof c.hours === "string") return `${c.hours} h`;
  if (typeof c.amount === "string") return `$${c.amount}${typeof c.method === "string" ? `, ${c.method.replace("_", " ")}` : ""}`;
  return null;
}

export function Timeline({ events }: { events: AuditEvent[] }) {
  if (events.length === 0) return <p className="text-steel">Nothing has happened yet.</p>;
  return (
    <ol className="relative ml-1.5 border-l-2 border-rule">
      {events.map((e) => {
        const extra = detail(e);
        return (
          <li key={e.id} className="relative pb-4 pl-5 last:pb-0">
            <span aria-hidden className="absolute top-1.5 -left-[7px] size-3 rounded-full border-2 border-paper bg-steel" />
            <p>
              {e.target_label && <span className="font-display font-semibold text-steel">{e.target_label} </span>}
              <span className="font-semibold">{e.actor_name}</span> {describe(e)}
            </p>
            {extra && <p className="text-sm text-ink-2">{extra}</p>}
            <p className="text-sm text-steel">{formatDateTime(e.created_at)}</p>
          </li>
        );
      })}
    </ol>
  );
}
