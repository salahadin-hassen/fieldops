export type Role = "owner" | "manager" | "technician";

export interface User { id: number; email: string; full_name: string }
export interface Organization {
  id: string; name: string; slug: string; timezone: string; default_tax_rate: string; payment_terms_days: number;
}
export interface MyMembership { id: string; role: Role; organization: Organization }
export interface Me { user: User; memberships: MyMembership[] }

export interface Page<T> { count: number; next: string | null; previous: string | null; results: T[] }

export interface MemberRef { id: string; full_name: string; role: Role }
export interface Member { id: string; role: Role; is_active: boolean; user: User; created_at: string }

export interface ServiceLocation {
  id: string; label: string; address_line1: string; address_line2: string; city: string; region: string;
  postal_code: string; access_notes: string; is_archived: boolean; one_line: string;
}
export interface Customer {
  id: string; name: string; company_name: string; email: string; phone: string; notes: string;
  is_archived: boolean; locations: ServiceLocation[]; created_at: string; updated_at: string;
}
export interface CustomerSummary { id: string; name: string; company_name: string; email: string; phone: string }

export type Priority = "low" | "normal" | "high" | "urgent";
export type RequestStatus = "open" | "estimating" | "approved" | "converted" | "cancelled";
export interface ServiceCategory { id: string; name: string; is_active: boolean }
export interface ServiceRequest {
  id: string; reference: string; number: number; status: RequestStatus; status_display: string; title: string;
  description: string; priority: Priority; customer: string; customer_detail: CustomerSummary; location: string;
  location_detail: ServiceLocation; category: string | null; category_name: string | null;
  owner: string | null; owner_detail: MemberRef | null; cancel_reason: string; created_at: string;
}

export type EstimateStatus = "draft" | "submitted" | "approved" | "rejected" | "superseded";
export interface EstimateLine {
  id: string; position: number; kind: "labor" | "material"; description: string; quantity: string;
  unit_price: string; total: string;
}
export interface Totals { labor: string; materials: string; subtotal: string; tax: string; total: string }
export interface EstimateDecision {
  id: string; outcome: "approved" | "rejected"; decided_by_name: string; method: string; reason: string;
  total_at_decision: string; recorded_by: MemberRef; recorded_at: string;
}
export interface Estimate {
  id: string; reference: string; number: number; version: number; status: EstimateStatus; status_display: string;
  service_request: string; service_request_reference: string; customer: CustomerSummary; tax_rate: string;
  notes: string; lines: EstimateLine[]; totals: Totals; decisions: EstimateDecision[];
  work_order: { id: string; reference: string } | null; previous_version: string | null; created_at: string;
}
export interface EstimateSummary { id: string; reference: string; version: number; status: EstimateStatus; total: string }

export type WorkOrderStatus =
  | "draft" | "scheduled" | "assigned" | "in_progress" | "on_hold" | "awaiting_review" | "completed" | "closed" | "cancelled";
export type WorkOrderAction =
  | "schedule" | "assign" | "unassign" | "start" | "pause" | "resume" | "submit" | "request_rework" | "approve"
  | "close" | "cancel";

export interface WorkOrderListItem {
  id: string; reference: string; number: number; title: string; status: WorkOrderStatus; status_display: string;
  priority: Priority; customer_name: string; location_summary: string; technician: MemberRef | null;
  scheduled_start: string | null; scheduled_end: string | null; is_overdue: boolean; created_at: string;
}
export interface LaborEntry { id: string; work_date: string; hours: string; description: string; technician: MemberRef; created_at: string }
export interface MaterialEntry { id: string; description: string; quantity: string; unit: string; recorded_by: MemberRef; created_at: string }
export interface WorkNote { id: string; body: string; author: MemberRef; created_at: string }
export interface Transition {
  id: string; action: string; from_status: WorkOrderStatus; to_status: WorkOrderStatus; reason: string;
  actor: MemberRef; created_at: string;
}
export interface WorkOrder extends WorkOrderListItem {
  description: string;
  service_request: { id: string; reference: string };
  estimate: { id: string; reference: string } | null;
  customer: { id: string; name: string; company_name: string; phone: string; email?: string };
  location: { id: string; label: string; one_line: string; access_notes: string };
  started_at: string | null; submitted_at: string | null; completed_at: string | null;
  completion_notes: string; cancel_reason: string;
  labor_entries: LaborEntry[]; material_entries: MaterialEntry[]; notes: WorkNote[]; transitions: Transition[];
  allowed_actions: WorkOrderAction[]; can_record_work: boolean; can_add_note: boolean;
  invoice: { id: string; reference: string; status: InvoiceStatus } | null;
}

export type InvoiceStatus = "draft" | "issued" | "paid" | "void";
export type PaymentMethod = "cash" | "check" | "card" | "bank_transfer" | "other";
export interface InvoiceTotals extends Totals { discount: string; paid: string; balance: string }
export interface Payment {
  id: string; amount: string; method: PaymentMethod; reference: string; received_on: string; recorded_by: MemberRef;
  created_at: string; voided_at: string | null; voided_by: MemberRef | null; void_reason: string;
}
export interface InvoiceListItem {
  id: string; reference: string; status: InvoiceStatus; status_display: string;
  work_order: { id: string; reference: string; title: string; status: WorkOrderStatus }; customer: { id: string; name: string };
  due_date: string | null; issued_at: string | null; totals: InvoiceTotals; is_overdue: boolean; created_at: string;
}
export interface Invoice extends InvoiceListItem {
  number: number; tax_rate: string; discount: string; notes: string; bill_to_name: string; bill_to_address: string;
  bill_to_email: string; paid_at: string | null; void_reason: string; lines: EstimateLine[]; payments: Payment[];
}

export interface TimeOff {
  id: string; technician: string; technician_name: string; starts_at: string; ends_at: string; reason: string;
  created_at: string; cancelled_at: string | null;
}
export interface ScheduleBoard { technicians: Member[]; work_orders: WorkOrderListItem[]; time_off: TimeOff[] }

export type NotificationStatus = "pending" | "sent" | "failed" | "not_sent";
export interface Notification {
  id: string; kind: string; kind_display: string; recipient_email: string; subject: string; status: NotificationStatus;
  attempts: number; last_error: string; next_attempt_at: string; sent_at: string | null; target_type: string;
  target_id: string; created_at: string;
}

export interface AuditEvent {
  id: string; action: string; actor_name: string; target_type: string; target_id: string; target_label: string;
  changes: Record<string, unknown>; created_at: string;
}

export interface Overview {
  requests_open: number; requests_estimating: number; estimates_awaiting_approval: number;
  estimates_ready_to_convert: number; work_orders_unscheduled: number; work_orders_unassigned: number;
  work_orders_in_progress: number; work_orders_awaiting_review: number; work_orders_today: number;
  work_orders_overdue: number;
}

export type InvitationStatus = "pending" | "accepted" | "revoked" | "expired";
export interface Invitation {
  id: string; email: string; role: Role; status: InvitationStatus; invited_by_name: string; created_at: string;
  expires_at: string; sent_count: number; accepted_at: string | null; revoked_at: string | null; invite_url?: string;
}
