import type {
  EstimateStatus, InvoiceStatus, NotificationStatus, Priority, RequestStatus, WorkOrderStatus,
} from "../../api/types";

type Tone = "draft" | "scheduled" | "active" | "review" | "done" | "stopped";

const toneClass: Record<Tone, string> = {
  draft: "text-st-draft border-st-draft/40 bg-st-draft/8",
  scheduled: "text-st-scheduled border-st-scheduled/35 bg-st-scheduled/8",
  active: "text-st-active border-st-active/40 bg-hivis/15",
  review: "text-st-review border-st-review/35 bg-st-review/8",
  done: "text-st-done border-st-done/35 bg-st-done/8",
  stopped: "text-st-stopped border-st-stopped/35 bg-st-stopped/8",
};

const workOrderTone: Record<WorkOrderStatus, Tone> = {
  draft: "draft", scheduled: "scheduled", assigned: "scheduled", in_progress: "active", on_hold: "active",
  awaiting_review: "review", completed: "done", closed: "done", cancelled: "stopped",
};
const requestTone: Record<RequestStatus, Tone> = {
  open: "draft", estimating: "scheduled", approved: "review", converted: "done", cancelled: "stopped",
};
const estimateTone: Record<EstimateStatus, Tone> = {
  draft: "draft", submitted: "review", approved: "done", rejected: "stopped", superseded: "draft",
};

const invoiceTone: Record<InvoiceStatus, Tone> = { draft: "draft", issued: "review", paid: "done", void: "stopped" };
const notificationTone: Record<NotificationStatus, Tone> = { pending: "scheduled", sent: "done", failed: "stopped", not_sent: "draft" };

function Pill({ tone, children }: { tone: Tone; children: string }) {
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-full border px-2 py-0.5 text-[13px] font-medium ${toneClass[tone]}`}>
      {children}
    </span>
  );
}

export const WorkOrderStatusBadge = ({ status, label }: { status: WorkOrderStatus; label: string }) => (
  <Pill tone={workOrderTone[status]}>{label}</Pill>
);
export const RequestStatusBadge = ({ status, label }: { status: RequestStatus; label: string }) => (
  <Pill tone={requestTone[status]}>{label}</Pill>
);
export const EstimateStatusBadge = ({ status, label }: { status: EstimateStatus; label: string }) => (
  <Pill tone={estimateTone[status]}>{label}</Pill>
);

const priorityClass: Record<Priority, string> = {
  low: "text-steel",
  normal: "text-ink",
  high: "text-st-active font-semibold",
  urgent: "text-st-stopped font-semibold",
};
export const PriorityText = ({ priority }: { priority: Priority }) => (
  <span className={`capitalize ${priorityClass[priority]}`}>{priority}</span>
);

export const OverdueFlag = () => (
  <span className="rounded-sm bg-st-stopped px-1.5 py-px text-[12px] font-semibold text-white">Overdue</span>
);
export const InvoiceStatusBadge = ({ status, label }: { status: InvoiceStatus; label: string }) => (
  <Pill tone={invoiceTone[status]}>{label}</Pill>
);
const NOTIFICATION_LABEL: Record<NotificationStatus, string> = { pending: "Queued", sent: "Sent", failed: "Failed", not_sent: "Not sent (email off)" };
export const NotificationStatusBadge = ({ status }: { status: NotificationStatus }) => (
  <Pill tone={notificationTone[status]}>{NOTIFICATION_LABEL[status]}</Pill>
);
