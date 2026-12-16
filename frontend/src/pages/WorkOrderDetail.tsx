import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, get, post } from "../api/client";
import type { Invoice, WorkOrder, WorkOrderAction } from "../api/types";
import { Button, ButtonLink } from "../components/ui/Button";
import { SelectField, TextArea, TextField } from "../components/ui/Field";
import { DefinitionList, Dialog, Section, Sheet } from "../components/ui/Layout";
import { ErrorState, Loading, MutationError } from "../components/ui/States";
import { InvoiceStatusBadge, OverdueFlag, PriorityText, WorkOrderStatusBadge } from "../components/ui/Status";
import { useOrg } from "../features/session";
import { ACTION_META, LIFECYCLE, lifecycleIndex } from "../features/workOrderActions";
import { formatDateTime, formatWindow, toLocalInput, todayISO } from "../lib/format";
import { useTechnicians } from "./WorkOrders";

function LifecycleRail({ wo }: { wo: WorkOrder }) {
  const current = lifecycleIndex(wo.status);
  if (wo.status === "cancelled") {
    return <p className="font-medium text-st-stopped">Cancelled{wo.cancel_reason ? `: ${wo.cancel_reason}` : ""}</p>;
  }
  return (
    <ol className="flex flex-wrap gap-x-1 gap-y-2" aria-label="Lifecycle">
      {LIFECYCLE.map((step, i) => {
        const state = i < current ? "done" : i === current ? "current" : "todo";
        return (
          <li
            key={step.status}
            aria-current={state === "current" ? "step" : undefined}
            className={`flex items-center gap-1.5 rounded-sm px-2 py-1 text-[13px] font-semibold ${
              state === "current" ? "bg-hivis text-ink" : state === "done" ? "bg-ink/8 text-ink" : "text-steel/80"
            }`}
          >
            <span className="font-display tabular-nums">{i + 1}</span>
            {state === "current" && wo.status === "on_hold" ? "On hold" : step.label}
          </li>
        );
      })}
    </ol>
  );
}

function DispatchPanel({ wo, onChange }: { wo: WorkOrder; onChange: (w: WorkOrder) => void }) {
  const { api, path } = useOrg();
  const technicians = useTechnicians();
  const initialStart = wo.scheduled_start ? new Date(wo.scheduled_start) : (() => {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    d.setHours(9, 0, 0, 0);
    return d;
  })();
  const initialEnd = wo.scheduled_end ? new Date(wo.scheduled_end) : new Date(initialStart.getTime() + 2 * 3600_000);
  const [start, setStart] = useState(toLocalInput(initialStart));
  const [end, setEnd] = useState(toLocalInput(initialEnd));
  const [technician, setTechnician] = useState(wo.technician?.id ?? "");
  const schedule = useMutation({
    mutationFn: () =>
      post<WorkOrder>(api(`work-orders/${wo.id}/schedule/`), {
        scheduled_start: new Date(start).toISOString(),
        scheduled_end: new Date(end).toISOString(),
      }),
    onSuccess: onChange,
  });
  const assign = useMutation({
    mutationFn: () => post<WorkOrder>(api(`work-orders/${wo.id}/assign/`), { technician }),
    onSuccess: onChange,
  });
  const unassign = useMutation({ mutationFn: () => post<WorkOrder>(api(`work-orders/${wo.id}/unassign/`)), onSuccess: onChange });
  const canSchedule = wo.allowed_actions.includes("schedule");
  const canAssign = wo.allowed_actions.includes("assign");
  if (!canSchedule && !canAssign) return null;
  const conflict = assign.error instanceof ApiError && ["schedule_conflict", "technician_unavailable"].includes(assign.error.code)
      ? assign.error
      : null;
  const conflictWo = conflict?.body.conflicting_work_order as { id: string; reference: string } | undefined;

  return (
    <Section title="Dispatch">
      <Sheet className="grid gap-5 p-4">
        {canSchedule && (
          <form
            className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              schedule.mutate();
            }}
          >
            <TextField label="Starts" type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} required />
            <TextField label="Ends" type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} required />
            <Button type="submit" variant={wo.status === "draft" ? "primary" : "secondary"} busy={schedule.isPending}>
              {wo.scheduled_start ? "Reschedule" : "Schedule"}
            </Button>
            <div className="sm:col-span-3"><MutationError error={schedule.error} /></div>
          </form>
        )}
        {canAssign && (
          <form
            className="grid gap-3 border-t border-rule pt-4 sm:grid-cols-[1fr_auto] sm:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              assign.mutate();
            }}
          >
            <SelectField label="Technician" value={technician} onChange={(e) => setTechnician(e.target.value)}>
              <option value="">Choose a technician</option>
              {technicians.data?.map((m) => (
                <option key={m.id} value={m.id}>{m.user.full_name}</option>
              ))}
            </SelectField>
            <div className="flex gap-2">
              <Button type="submit" variant={wo.status === "scheduled" ? "primary" : "secondary"} disabled={!technician || technician === wo.technician?.id} busy={assign.isPending}>
                {wo.technician ? "Reassign" : "Assign"}
              </Button>
              {wo.allowed_actions.includes("unassign") && (
                <Button variant="ghost" busy={unassign.isPending} onClick={() => unassign.mutate()}>Unassign</Button>
              )}
            </div>
            <div className="sm:col-span-2">
              {conflict ? (
                <p role="alert" className="rounded-md bg-st-stopped/8 px-3 py-2 text-sm text-st-stopped">
                  {conflict.message}{" "}
                  {conflictWo && <Link className="font-semibold underline" to={path(`work-orders/${conflictWo.id}`)}>View {conflictWo.reference}</Link>}
                </p>
              ) : (
                <MutationError error={assign.error ?? unassign.error} />
              )}
            </div>
          </form>
        )}
      </Sheet>
    </Section>
  );
}

const INVOICE_LABEL = { draft: "Draft", issued: "Issued", paid: "Paid", void: "Void" } as const;

/** Completed work is billed here; the job closes only once its invoice is paid (ADR-0008). */
function BillingPanel({ wo }: { wo: WorkOrder }) {
  const { api, path, slug } = useOrg();
  const client = useQueryClient();
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: () => post<Invoice>(api("invoices/"), { work_order: wo.id }),
    onSuccess: (inv) => {
      client.invalidateQueries({ queryKey: [slug, "invoices"] });
      navigate(path(`invoices/${inv.id}`));
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "already_exists" && typeof error.body.existing_id === "string") {
        navigate(path(`invoices/${error.body.existing_id}`));
      }
    },
  });
  if (wo.status !== "completed" && wo.status !== "closed") return null;
  const inv = wo.invoice;
  const hint =
    wo.status === "closed"
      ? "Paid and closed."
      : !inv
        ? "Create the invoice from the approved estimate. You can adjust lines before issuing it."
        : inv.status === "draft"
          ? "Issue the invoice, then record the customer's payment."
          : inv.status === "issued"
            ? "Record the customer's payment. The job can be closed once the invoice is paid."
            : "The invoice is paid. Close the job to finish it.";
  return (
    <Section title="Billing">
      <Sheet className="flex flex-wrap items-center justify-between gap-4 p-4">
        <div className="min-w-0">
          {inv ? (
            <p className="flex flex-wrap items-center gap-2">
              <Link className="font-display text-[19px] font-semibold hover:underline" to={path(`invoices/${inv.id}`)}>{inv.reference}</Link>
              <InvoiceStatusBadge status={inv.status} label={INVOICE_LABEL[inv.status]} />
            </p>
          ) : (
            <p className="font-semibold">Not invoiced yet</p>
          )}
          <p className="text-sm text-steel">{hint}</p>
          <MutationError error={create.error} />
        </div>
        {inv ? (
          <ButtonLink to={path(`invoices/${inv.id}`)} variant={inv.status === "paid" ? "secondary" : "primary"}>Open invoice</ButtonLink>
        ) : (
          <Button variant="primary" busy={create.isPending} onClick={() => create.mutate()}>Create invoice</Button>
        )}
      </Sheet>
    </Section>
  );
}

type SimpleAction = keyof typeof ACTION_META;

function ActionBar({ wo, onChange }: { wo: WorkOrder; onChange: (w: WorkOrder) => void }) {
  const { api } = useOrg();
  const [pending, setPending] = useState<SimpleAction | null>(null);
  const [text, setText] = useState("");
  const run = useMutation({
    mutationFn: ({ name, body }: { name: SimpleAction; body: object }) =>
      post<WorkOrder>(api(`work-orders/${wo.id}/${name.replaceAll("_", "-")}/`), body),
    onSuccess: (data) => {
      onChange(data);
      setPending(null);
      setText("");
    },
  });
  // "Close job" appears only once the invoice is paid; the server enforces the same rule.
  const actions = wo.allowed_actions.filter(
    (a): a is SimpleAction => a in ACTION_META && (a !== "close" || wo.invoice?.status === "paid"),
  );
  if (actions.length === 0) return null;
  const meta = pending ? ACTION_META[pending] : null;
  return (
    <>
      <div className="flex flex-wrap gap-2">
        {actions.map((name) => {
          const m = ACTION_META[name];
          return (
            <Button
              key={name}
              variant={m.tone}
              busy={run.isPending && run.variables?.name === name}
              onClick={() => (m.needs ? setPending(name) : run.mutate({ name, body: {} }))}
            >
              {m.label}
            </Button>
          );
        })}
      </div>
      {!pending && <div className="mt-2"><MutationError error={run.error} /></div>}
      <Dialog open={pending !== null} onClose={() => setPending(null)} title={meta?.label ?? ""}>
        <form
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (pending && meta?.needs) run.mutate({ name: pending, body: { [meta.needs]: text } });
          }}
        >
          <TextArea label={meta?.confirm ?? "Details"} rows={4} value={text} onChange={(e) => setText(e.target.value)} required />
          <MutationError error={run.error} />
          <div className="flex gap-2">
            <Button type="submit" variant={meta?.tone === "danger" ? "danger" : "primary"} busy={run.isPending} disabled={!text.trim()}>
              {meta?.label}
            </Button>
            <Button onClick={() => setPending(null)}>Back</Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}

function RecordWork({ wo, refresh }: { wo: WorkOrder; refresh: () => void }) {
  const { api } = useOrg();
  const [labor, setLabor] = useState({ work_date: todayISO(), hours: "", description: "" });
  const [material, setMaterial] = useState({ description: "", quantity: "1", unit: "ea" });
  const addLabor = useMutation({
    mutationFn: () => post(api(`work-orders/${wo.id}/labor/`), labor),
    onSuccess: () => {
      setLabor({ ...labor, hours: "", description: "" });
      refresh();
    },
  });
  const addMaterial = useMutation({
    mutationFn: () => post(api(`work-orders/${wo.id}/materials/`), material),
    onSuccess: () => {
      setMaterial({ description: "", quantity: "1", unit: "ea" });
      refresh();
    },
  });
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <form
        aria-label="Record labor"
        className="grid gap-3 rounded-md border border-rule bg-sheet p-4"
        onSubmit={(e) => {
          e.preventDefault();
          addLabor.mutate();
        }}
      >
        <h3 className="font-display text-lg font-semibold">Record labor</h3>
        <div className="grid grid-cols-2 gap-3">
          <TextField label="Date" type="date" value={labor.work_date} max={todayISO()} onChange={(e) => setLabor({ ...labor, work_date: e.target.value })} required />
          <TextField label="Hours" inputMode="decimal" value={labor.hours} onChange={(e) => setLabor({ ...labor, hours: e.target.value })} required />
        </div>
        <TextField label="What you did" value={labor.description} onChange={(e) => setLabor({ ...labor, description: e.target.value })} required />
        <MutationError error={addLabor.error} />
        <Button type="submit" busy={addLabor.isPending} disabled={!labor.hours || !labor.description.trim()}>Add labor</Button>
      </form>
      <form
        aria-label="Record materials"
        className="grid gap-3 rounded-md border border-rule bg-sheet p-4"
        onSubmit={(e) => {
          e.preventDefault();
          addMaterial.mutate();
        }}
      >
        <h3 className="font-display text-lg font-semibold">Record materials</h3>
        <TextField label="Part or material" value={material.description} onChange={(e) => setMaterial({ ...material, description: e.target.value })} required />
        <div className="grid grid-cols-2 gap-3">
          <TextField label="Quantity" inputMode="decimal" value={material.quantity} onChange={(e) => setMaterial({ ...material, quantity: e.target.value })} required />
          <TextField label="Unit" value={material.unit} onChange={(e) => setMaterial({ ...material, unit: e.target.value })} />
        </div>
        <MutationError error={addMaterial.error} />
        <Button type="submit" busy={addMaterial.isPending} disabled={!material.description.trim()}>Add material</Button>
      </form>
    </div>
  );
}

function NoteForm({ wo, refresh }: { wo: WorkOrder; refresh: () => void }) {
  const { api } = useOrg();
  const [body, setBody] = useState("");
  const add = useMutation({
    mutationFn: () => post(api(`work-orders/${wo.id}/notes/`), { body }),
    onSuccess: () => {
      setBody("");
      refresh();
    },
  });
  return (
    <form
      className="mt-3 grid gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <TextArea label="Add a note" rows={2} value={body} onChange={(e) => setBody(e.target.value)} />
      <MutationError error={add.error} />
      <div><Button type="submit" busy={add.isPending} disabled={!body.trim()}>Add note</Button></div>
    </form>
  );
}

const ACTION_PAST: Partial<Record<WorkOrderAction, string>> = {
  schedule: "Scheduled", assign: "Assigned", unassign: "Unassigned", start: "Started", pause: "Put on hold",
  resume: "Resumed", submit: "Submitted for review", request_rework: "Sent back for rework", approve: "Approved",
  close: "Closed", cancel: "Cancelled",
};

export function WorkOrderDetailPage() {
  const { id = "" } = useParams();
  const { api, path, slug, isManager } = useOrg();
  const client = useQueryClient();
  const key = [slug, "work-order", id];
  const query = useQuery({ queryKey: key, queryFn: () => get<WorkOrder>(api(`work-orders/${id}/`)) });
  const onChange = (data: WorkOrder) => {
    client.setQueryData(key, data);
    client.invalidateQueries({ queryKey: [slug, "work-orders"] });
    client.invalidateQueries({ queryKey: [slug, "overview"] });
  };
  const refresh = () => client.invalidateQueries({ queryKey: key });

  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  const wo = query.data;
  const totalHours = wo.labor_entries.reduce((sum, l) => sum + Number(l.hours), 0);

  return (
    <>
      {/* The ticket: the one bold element in the product. */}
      <header className="mb-6 overflow-hidden rounded-md border border-rule bg-sheet">
        <div className="flex">
          <div aria-hidden className={`w-2 shrink-0 ${wo.status === "in_progress" || wo.status === "on_hold" ? "bg-hivis" : "bg-ink"}`} />
          <div className="min-w-0 flex-1 p-5">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="min-w-0">
                <p className="font-display text-[44px] leading-none font-bold tracking-tight">{wo.reference}</p>
                <h1 className="mt-1 text-xl font-semibold">{wo.title}</h1>
                <p className="mt-1 flex flex-wrap items-center gap-2 text-steel">
                  <WorkOrderStatusBadge status={wo.status} label={wo.status_display} />
                  <PriorityText priority={wo.priority} /> priority
                  {wo.is_overdue && <OverdueFlag />}
                </p>
              </div>
              <ActionBar wo={wo} onChange={onChange} />
            </div>
            <div className="mt-5 border-t border-rule pt-4">
              <LifecycleRail wo={wo} />
            </div>
          </div>
        </div>
      </header>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <div>
          {isManager && <BillingPanel wo={wo} />}
          {isManager && <DispatchPanel wo={wo} onChange={onChange} />}
          <Section title="Job">
            <Sheet className="p-4">
              <DefinitionList
                items={[
                  ["When", formatWindow(wo.scheduled_start, wo.scheduled_end)],
                  ["Technician", wo.technician?.full_name ?? "Unassigned"],
                  ["Customer", isManager ? <Link key="c" className="underline" to={path(`customers/${wo.customer.id}`)}>{wo.customer.name}</Link> : wo.customer.name],
                  ["Phone", wo.customer.phone ? <a key="p" className="underline" href={`tel:${wo.customer.phone}`}>{wo.customer.phone}</a> : "—"],
                  ["Site", <span key="s">{wo.location.label}: {wo.location.one_line}</span>],
                  ["Access", wo.location.access_notes || "—"],
                  ...(isManager
                    ? ([
                        ["Request", <Link key="r" className="underline" to={path(`requests/${wo.service_request.id}`)}>{wo.service_request.reference}</Link>],
                        ["Estimate", wo.estimate ? <Link key="e" className="underline" to={path(`estimates/${wo.estimate.id}`)}>{wo.estimate.reference}</Link> : "—"],
                      ] as [string, React.ReactNode][])
                    : []),
                ]}
              />
              <p className="mt-4 border-t border-rule pt-4 whitespace-pre-line">{wo.description}</p>
            </Sheet>
          </Section>
          {wo.can_record_work && (
            <Section title="Record work">
              <RecordWork wo={wo} refresh={refresh} />
            </Section>
          )}
          <Section title={`Labor (${totalHours.toFixed(2)} h)`}>
            {wo.labor_entries.length === 0 ? <p className="text-steel">No labor recorded.</p> : (
              <ul className="divide-y divide-rule rounded-md border border-rule bg-sheet">
                {wo.labor_entries.map((l) => (
                  <li key={l.id} className="flex justify-between gap-4 px-4 py-2.5">
                    <span>{l.description}<span className="block text-sm text-steel">{l.technician.full_name}, {l.work_date}</span></span>
                    <span className="font-semibold tabular-nums">{l.hours} h</span>
                  </li>
                ))}
              </ul>
            )}
          </Section>
          <Section title="Materials used">
            {wo.material_entries.length === 0 ? <p className="text-steel">No materials recorded.</p> : (
              <ul className="divide-y divide-rule rounded-md border border-rule bg-sheet">
                {wo.material_entries.map((m) => (
                  <li key={m.id} className="flex justify-between gap-4 px-4 py-2.5">
                    <span>{m.description}</span>
                    <span className="tabular-nums">{m.quantity} {m.unit}</span>
                  </li>
                ))}
              </ul>
            )}
          </Section>
          {wo.completion_notes && (
            <Section title="Completion notes">
              <Sheet className="p-4"><p className="whitespace-pre-line">{wo.completion_notes}</p></Sheet>
            </Section>
          )}
        </div>
        <div>
          <Section title="Notes">
            {wo.notes.length === 0 ? <p className="text-steel">No notes yet.</p> : (
              <ul className="flex flex-col gap-3">
                {wo.notes.map((n) => (
                  <li key={n.id} className="rounded-md border border-rule bg-sheet px-4 py-3">
                    <p className="whitespace-pre-line">{n.body}</p>
                    <p className="mt-1 text-sm text-steel">{n.author.full_name}, {formatDateTime(n.created_at)}</p>
                  </li>
                ))}
              </ul>
            )}
            {wo.can_add_note && <NoteForm wo={wo} refresh={refresh} />}
          </Section>
          <Section title="History">
            <ol className="relative ml-1.5 border-l-2 border-rule">
              {wo.transitions.map((t) => (
                <li key={t.id} className="relative pb-4 pl-5 last:pb-0">
                  <span aria-hidden className="absolute top-1.5 -left-[7px] size-3 rounded-full border-2 border-paper bg-steel" />
                  <p><span className="font-semibold">{ACTION_PAST[t.action as WorkOrderAction] ?? t.action}</span> by {t.actor.full_name}</p>
                  {t.reason && <p className="text-sm">“{t.reason}”</p>}
                  <p className="text-sm text-steel">{formatDateTime(t.created_at)}</p>
                </li>
              ))}
              {wo.transitions.length === 0 && <li className="pl-5 text-steel">Created {formatDateTime(wo.created_at)}. Not scheduled yet.</li>}
            </ol>
          </Section>
        </div>
      </div>
    </>
  );
}
