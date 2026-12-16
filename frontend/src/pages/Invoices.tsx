import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { ApiError, del, get, patch, post, qs } from "../api/client";
import type { EstimateLine, Invoice, InvoiceListItem, Page, PaymentMethod } from "../api/types";
import { Button } from "../components/ui/Button";
import { SelectField, TextArea, TextField } from "../components/ui/Field";
import { Dialog, PageHeader, Section, Sheet } from "../components/ui/Layout";
import { EmptyState, ErrorState, Loading, MutationError } from "../components/ui/States";
import { InvoiceStatusBadge, OverdueFlag } from "../components/ui/Status";
import { Pager, Table, Td } from "../components/ui/Table";
import { useOrg } from "../features/session";
import { formatDateTime, formatMoney, todayISO } from "../lib/format";

const PAGE_SIZE = 25;
const FILTERS = [
  ["unpaid", "Unpaid"],
  ["draft", "Drafts"],
  ["paid", "Paid"],
  ["void", "Void"],
  ["", "All"],
] as const;

export const PAYMENT_METHODS: [PaymentMethod, string][] = [
  ["check", "Check"],
  ["cash", "Cash"],
  ["card", "Card (taken outside FieldOps)"],
  ["bank_transfer", "Bank transfer"],
  ["other", "Other"],
];
const methodLabel = (m: PaymentMethod) => PAYMENT_METHODS.find(([v]) => v === m)?.[1].replace(/ \(.*\)/, "") ?? m;

const formatDate = (iso: string | null) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { dateStyle: "medium" }) : "—";

export function InvoicesPage() {
  const { api, path, slug } = useOrg();
  const [status, setStatus] = useState<string>("unpaid");
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: [slug, "invoices", { status, page }],
    queryFn: () => get<Page<InvoiceListItem>>(api(`invoices/${qs({ status, page, page_size: PAGE_SIZE })}`)),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader title="Invoices" meta="Drafted from the approved estimate once a job is completed. Close the job when its invoice is paid." />
      <div role="group" aria-label="Show" className="mb-4 flex flex-wrap gap-1.5">
        {FILTERS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            aria-pressed={status === value}
            onClick={() => { setStatus(value); setPage(1); }}
            className={`rounded-md border px-3 py-1.5 text-sm font-semibold ${
              status === value ? "border-ink bg-ink text-white" : "border-rule bg-sheet text-ink hover:border-steel"
            }`}
          >
            {label}
          </button>
        ))}
      </div>
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : query.data.count === 0 ? (
        <EmptyState title={status === "unpaid" ? "Nothing waiting on payment" : "No invoices match"}>
          To bill a job, open a completed work order and choose “Create invoice”.
        </EmptyState>
      ) : (
        <>
          <Table label="Invoices" head={["Invoice", "Customer", "Due", "Total", "Balance", "Status"]}>
            {query.data.results.map((inv) => (
              <tr key={inv.id} className="hover:bg-paper/70">
                <Td>
                  <Link to={path(`invoices/${inv.id}`)} className="font-display text-[17px] font-semibold hover:underline">
                    {inv.reference}
                  </Link>
                  <div className="text-sm text-steel">{inv.work_order.reference}: {inv.work_order.title}</div>
                </Td>
                <Td>{inv.customer.name}</Td>
                <Td className="whitespace-nowrap">
                  {inv.status === "draft" ? <span className="text-steel">Not issued</span> : formatDate(inv.due_date)}
                  {inv.is_overdue && <div className="mt-1"><OverdueFlag /></div>}
                </Td>
                <Td className="text-right tabular-nums">{formatMoney(inv.totals.total)}</Td>
                <Td className="text-right font-semibold tabular-nums">{inv.status === "void" ? "—" : formatMoney(inv.totals.balance)}</Td>
                <Td><InvoiceStatusBadge status={inv.status} label={inv.status_display} /></Td>
              </tr>
            ))}
          </Table>
          <Pager page={page} count={query.data.count} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </>
  );
}

type LineDraft = { kind: "labor" | "material"; description: string; quantity: string; unit_price: string };
const emptyLine: LineDraft = { kind: "labor", description: "", quantity: "1", unit_price: "" };

function LineDialog({
  invoice, line, onClose, onSaved,
}: { invoice: Invoice; line: EstimateLine | "new" | null; onClose: () => void; onSaved: (i: Invoice) => void }) {
  const { api } = useOrg();
  const [values, setValues] = useState<LineDraft>(emptyLine);
  const [openedFor, setOpenedFor] = useState<typeof line>(null);
  if (line !== openedFor) {
    // Reset the form whenever a different line is opened.
    setOpenedFor(line);
    setValues(line && line !== "new" ? { kind: line.kind, description: line.description, quantity: line.quantity, unit_price: line.unit_price } : emptyLine);
  }
  const save = useMutation({
    mutationFn: () =>
      line === "new"
        ? post<Invoice>(api(`invoices/${invoice.id}/lines/`), values)
        : patch<Invoice>(api(`invoices/${invoice.id}/lines/${(line as EstimateLine).id}/`), values),
    onSuccess: (data) => { onSaved(data); onClose(); },
  });
  const fields = save.error instanceof ApiError ? save.error.body.fields : {};
  return (
    <Dialog open={line !== null} onClose={onClose} title={line === "new" ? "Add a line" : "Edit line"}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <SelectField label="Type" value={values.kind} onChange={(e) => setValues({ ...values, kind: e.target.value as LineDraft["kind"] })}>
          <option value="labor">Labor</option>
          <option value="material">Material</option>
        </SelectField>
        <TextField label="Description" value={values.description} error={fields.description?.[0]} onChange={(e) => setValues({ ...values, description: e.target.value })} required />
        <div className="grid grid-cols-2 gap-3">
          <TextField label="Qty / hours" inputMode="decimal" value={values.quantity} error={fields.quantity?.[0]} onChange={(e) => setValues({ ...values, quantity: e.target.value })} required />
          <TextField label="Unit price" inputMode="decimal" value={values.unit_price} error={fields.unit_price?.[0]} onChange={(e) => setValues({ ...values, unit_price: e.target.value })} required />
        </div>
        {Object.keys(fields).length === 0 && <MutationError error={save.error} />}
        <div className="flex gap-2">
          <Button type="submit" variant="primary" busy={save.isPending}>{line === "new" ? "Add line" : "Save line"}</Button>
          <Button onClick={onClose}>Back</Button>
        </div>
      </form>
    </Dialog>
  );
}

function newKey() {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `k-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

/**
 * One Idempotency-Key per payment the user means to record (ADR-0009): it is created when the
 * form opens and reused for every retry of that submission, so a double click or a resend after a
 * dropped connection can never record the money twice. A new key is drawn only after success.
 */
export function RecordPaymentDialog({
  invoice, open, onClose, onSaved,
}: { invoice: Invoice; open: boolean; onClose: () => void; onSaved: (i: Invoice) => void }) {
  const { api } = useOrg();
  const key = useRef(newKey());
  const [values, setValues] = useState({ amount: invoice.totals.balance, method: "check" as PaymentMethod, reference: "", received_on: todayISO() });
  const record = useMutation({
    mutationFn: () => post<Invoice>(api(`invoices/${invoice.id}/payments/`), values, { "Idempotency-Key": key.current }),
    onSuccess: (data) => {
      key.current = newKey();
      // Next payment defaults to what is still owed. After a failure the form (and key) are kept as is.
      setValues((v) => ({ ...v, amount: data.totals.balance, reference: "" }));
      onSaved(data);
      onClose();
    },
    onError: (error) => {
      // The key was used for a different payment: start a fresh attempt rather than replaying.
      if (error instanceof ApiError && error.code === "idempotency_key_reused") key.current = newKey();
    },
  });
  const fields = record.error instanceof ApiError ? record.error.body.fields : {};
  return (
    <Dialog open={open} onClose={onClose} title={`Record a payment on ${invoice.reference}`}>
      <p className="mb-4 text-sm text-steel">
        Records money you have already received. FieldOps does not charge cards or move money.
      </p>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); record.mutate(); }}>
        <div className="grid grid-cols-2 gap-3">
          <TextField label="Amount" inputMode="decimal" value={values.amount} error={fields.amount?.[0]} onChange={(e) => setValues({ ...values, amount: e.target.value })} required />
          <TextField label="Received on" type="date" max={todayISO()} value={values.received_on} error={fields.received_on?.[0]} onChange={(e) => setValues({ ...values, received_on: e.target.value })} required />
        </div>
        <SelectField label="Method" value={values.method} onChange={(e) => setValues({ ...values, method: e.target.value as PaymentMethod })}>
          {PAYMENT_METHODS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </SelectField>
        <TextField label="Reference (check number, transfer ID)" value={values.reference} onChange={(e) => setValues({ ...values, reference: e.target.value })} />
        <p className="text-sm text-steel">Balance due: <span className="font-semibold text-ink tabular-nums">{formatMoney(invoice.totals.balance)}</span></p>
        {Object.keys(fields).length === 0 && <MutationError error={record.error} />}
        <div className="flex gap-2">
          <Button type="submit" variant="primary" busy={record.isPending}>Record payment</Button>
          <Button onClick={onClose}>Back</Button>
        </div>
      </form>
    </Dialog>
  );
}

function ReasonDialog({
  open, title, label, action, onClose, onSubmit, busy, error,
}: { open: boolean; title: string; label: string; action: string; onClose: () => void; onSubmit: (reason: string) => void; busy: boolean; error: unknown }) {
  const [reason, setReason] = useState("");
  return (
    <Dialog open={open} onClose={onClose} title={title}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); onSubmit(reason); }}>
        <TextArea label={label} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} required />
        <MutationError error={error} />
        <div className="flex gap-2">
          <Button type="submit" variant="danger" busy={busy} disabled={!reason.trim()}>{action}</Button>
          <Button onClick={onClose}>Back</Button>
        </div>
      </form>
    </Dialog>
  );
}

function Charges({ invoice, onSaved }: { invoice: Invoice; onSaved: (i: Invoice) => void }) {
  const { api } = useOrg();
  const [values, setValues] = useState({ discount: invoice.discount, tax_rate: invoice.tax_rate, due_date: invoice.due_date ?? "", notes: invoice.notes });
  const save = useMutation({
    mutationFn: () => patch<Invoice>(api(`invoices/${invoice.id}/`), { ...values, due_date: values.due_date || null }),
    onSuccess: onSaved,
  });
  const fields = save.error instanceof ApiError ? save.error.body.fields : {};
  return (
    <form aria-label="Invoice terms" className="grid gap-3 border-t border-rule bg-paper/50 p-4 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <TextField label="Discount ($)" inputMode="decimal" value={values.discount} error={fields.discount?.[0]} onChange={(e) => setValues({ ...values, discount: e.target.value })} />
      <TextField label="Tax rate (%)" inputMode="decimal" value={values.tax_rate} error={fields.tax_rate?.[0]} onChange={(e) => setValues({ ...values, tax_rate: e.target.value })} />
      <TextField label="Due date" type="date" value={values.due_date} error={fields.due_date?.[0]} onChange={(e) => setValues({ ...values, due_date: e.target.value })} />
      <div className="sm:col-span-3">
        <TextArea label="Note to the customer" rows={2} value={values.notes} onChange={(e) => setValues({ ...values, notes: e.target.value })} />
      </div>
      <div className="flex items-center gap-3 sm:col-span-3">
        <Button type="submit" busy={save.isPending}>Save terms</Button>
        {Object.keys(fields).length === 0 && <MutationError error={save.error} />}
      </div>
    </form>
  );
}

export function InvoiceDetailPage() {
  const { id = "" } = useParams();
  const { api, path, slug } = useOrg();
  const client = useQueryClient();
  const key = [slug, "invoice", id];
  const query = useQuery({ queryKey: key, queryFn: () => get<Invoice>(api(`invoices/${id}/`)) });
  const [editing, setEditing] = useState<EstimateLine | "new" | null>(null);
  const [paying, setPaying] = useState(false);
  const [voiding, setVoiding] = useState(false);
  const [voidingPayment, setVoidingPayment] = useState<string | null>(null);

  const saved = (data: Invoice) => {
    client.setQueryData(key, data);
    client.invalidateQueries({ queryKey: [slug, "invoices"] });
    client.invalidateQueries({ queryKey: [slug, "work-order", data.work_order.id] });
  };
  const issue = useMutation({ mutationFn: () => post<Invoice>(api(`invoices/${id}/issue/`)), onSuccess: saved });
  const removeLine = useMutation({ mutationFn: (lineId: string) => del<Invoice>(api(`invoices/${id}/lines/${lineId}/`)), onSuccess: saved });
  const voidInvoice = useMutation({
    mutationFn: (reason: string) => post<Invoice>(api(`invoices/${id}/void/`), { reason }),
    onSuccess: (data) => { saved(data); setVoiding(false); },
  });
  const voidPayment = useMutation({
    mutationFn: ({ paymentId, reason }: { paymentId: string; reason: string }) =>
      post<Invoice>(api(`invoices/${id}/payments/${paymentId}/void/`), { reason }),
    onSuccess: (data) => { saved(data); setVoidingPayment(null); },
  });

  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  const inv = query.data;
  const draft = inv.status === "draft";
  const t = inv.totals;
  const livePayments = inv.payments.filter((p) => !p.voided_at);
  const issueFields = issue.error instanceof ApiError ? Object.values(issue.error.body.fields).flat() : [];

  return (
    <>
      <PageHeader
        title={<span className="flex flex-wrap items-center gap-3">{inv.reference} <InvoiceStatusBadge status={inv.status} label={inv.status_display} />{inv.is_overdue && <OverdueFlag />}</span>}
        meta={<>For <Link className="underline" to={path(`work-orders/${inv.work_order.id}`)}>{inv.work_order.reference}</Link>, {inv.work_order.title}</>}
        actions={
          <>
            {draft && <Button variant="primary" busy={issue.isPending} disabled={inv.lines.length === 0} onClick={() => issue.mutate()}>Issue invoice</Button>}
            {inv.status === "issued" && <Button variant="primary" onClick={() => setPaying(true)}>Record payment</Button>}
            {(draft || (inv.status === "issued" && livePayments.length === 0)) && (
              <Button variant="danger" onClick={() => setVoiding(true)}>Void invoice</Button>
            )}
          </>
        }
      />
      {(issue.error != null) && (
        <div className="mb-4" role="alert">
          <MutationError error={issue.error} />
          {issueFields.map((m) => <p key={m} className="mt-1 text-sm text-st-stopped">{m}</p>)}
        </div>
      )}
      {inv.status === "void" && (
        <p className="mb-4 rounded-md bg-st-stopped/8 px-3 py-2 text-st-stopped">Voided: “{inv.void_reason}”. Create a new invoice from the work order if the job still needs billing.</p>
      )}

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div>
          <Sheet className="overflow-hidden">
            <div className="grid gap-4 p-5 sm:grid-cols-2">
              <div>
                <p className="text-sm text-steel">Bill to</p>
                {draft ? (
                  <p className="text-steel">{inv.customer.name}. The address is copied from the customer record when you issue.</p>
                ) : (
                  <>
                    <p className="font-semibold">{inv.bill_to_name}</p>
                    <p className="whitespace-pre-line">{inv.bill_to_address}</p>
                    {inv.bill_to_email && <p className="text-steel">{inv.bill_to_email}</p>}
                  </>
                )}
              </div>
              <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 sm:justify-self-end">
                <dt className="text-steel">Issued</dt><dd>{inv.issued_at ? formatDateTime(inv.issued_at) : "Not yet"}</dd>
                <dt className="text-steel">Due</dt><dd>{formatDate(inv.due_date)}</dd>
                {inv.paid_at && (<><dt className="text-steel">Paid</dt><dd>{formatDateTime(inv.paid_at)}</dd></>)}
              </dl>
            </div>
            <div className="overflow-x-auto border-t border-rule">
              <table className="w-full text-left text-[14.5px]" aria-label="Invoice lines">
                <thead>
                  <tr className="border-b border-rule bg-paper/60 text-steel">
                    <th scope="col" className="px-4 py-2 font-semibold">Description</th>
                    <th scope="col" className="px-4 py-2 text-right font-semibold">Qty</th>
                    <th scope="col" className="px-4 py-2 text-right font-semibold">Price</th>
                    <th scope="col" className="px-4 py-2 text-right font-semibold">Amount</th>
                    {draft && <th scope="col"><span className="sr-only">Edit</span></th>}
                  </tr>
                </thead>
                <tbody>
                  {inv.lines.map((l) => (
                    <tr key={l.id} className="border-b border-rule/70">
                      <td className="px-4 py-2.5"><span>{l.description}</span><span className="ml-2 text-sm text-steel capitalize">{l.kind}</span></td>
                      <td className="px-4 py-2.5 text-right tabular-nums">{l.quantity}</td>
                      <td className="px-4 py-2.5 text-right tabular-nums">{formatMoney(l.unit_price)}</td>
                      <td className="px-4 py-2.5 text-right font-medium tabular-nums">{formatMoney(l.total)}</td>
                      {draft && (
                        <td className="px-2 py-1.5 text-right whitespace-nowrap">
                          <Button variant="ghost" onClick={() => setEditing(l)} aria-label={`Edit ${l.description}`}>Edit</Button>
                          <Button variant="ghost" busy={removeLine.isPending && removeLine.variables === l.id} onClick={() => removeLine.mutate(l.id)} aria-label={`Remove ${l.description}`}>Remove</Button>
                        </td>
                      )}
                    </tr>
                  ))}
                  {inv.lines.length === 0 && (
                    <tr><td colSpan={5} className="px-4 py-6 text-center text-steel">No lines. Add what the customer is paying for.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
            {draft && <div className="border-t border-rule px-4 py-3"><Button onClick={() => setEditing("new")}>Add line</Button></div>}
            <dl className="ml-auto grid max-w-xs grid-cols-[1fr_auto] gap-x-6 gap-y-1 border-t border-rule p-5 tabular-nums">
              <dt className="text-steel">Labor</dt><dd className="text-right">{formatMoney(t.labor)}</dd>
              <dt className="text-steel">Materials</dt><dd className="text-right">{formatMoney(t.materials)}</dd>
              {Number(t.discount) > 0 && (<><dt className="text-steel">Discount</dt><dd className="text-right">−{formatMoney(t.discount)}</dd></>)}
              <dt className="text-steel">Tax ({Number(inv.tax_rate)}%)</dt><dd className="text-right">{formatMoney(t.tax)}</dd>
              <dt className="border-t border-rule pt-1 font-semibold">Total</dt><dd className="border-t border-rule pt-1 text-right font-semibold">{formatMoney(t.total)}</dd>
              {Number(t.paid) > 0 && (<><dt className="text-steel">Paid</dt><dd className="text-right">−{formatMoney(t.paid)}</dd></>)}
            </dl>
            {inv.status !== "void" && (
              <div className="flex items-baseline justify-between gap-4 border-t-4 border-ink bg-paper/60 px-5 py-4">
                <span className="font-display text-xl font-semibold">Balance due</span>
                <span className="font-display text-[34px] leading-none font-bold tabular-nums">{formatMoney(t.balance)}</span>
              </div>
            )}
            {draft && <Charges invoice={inv} onSaved={saved} />}
            {!draft && inv.notes && <p className="border-t border-rule p-5 whitespace-pre-line">{inv.notes}</p>}
          </Sheet>
        </div>

        <div>
          <Section title="Payments">
            {inv.payments.length === 0 ? (
              <p className="text-steel">{inv.status === "issued" ? "No payments recorded yet." : draft ? "Issue the invoice to record payments." : "No payments."}</p>
            ) : (
              <ul className="divide-y divide-rule rounded-md border border-rule bg-sheet">
                {inv.payments.map((p) => (
                  <li key={p.id} className={`px-4 py-3 ${p.voided_at ? "text-steel" : ""}`}>
                    <div className="flex items-baseline justify-between gap-3">
                      <span className={`font-semibold tabular-nums ${p.voided_at ? "line-through" : ""}`}>{formatMoney(p.amount)}</span>
                      <span className="text-sm">{methodLabel(p.method)}{p.reference && `, ${p.reference}`}</span>
                    </div>
                    <p className="text-sm text-steel">Received {formatDate(p.received_on)}, recorded by {p.recorded_by.full_name}</p>
                    {p.voided_at ? (
                      <p className="mt-1 text-sm text-st-stopped">Voided by {p.voided_by?.full_name}: “{p.void_reason}”</p>
                    ) : (
                      inv.status !== "void" && inv.work_order.status !== "closed" && (
                        <button type="button" className="mt-1 text-sm font-semibold text-st-stopped underline" onClick={() => setVoidingPayment(p.id)}>
                          Void this payment
                        </button>
                      )
                    )}
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-3 text-sm text-steel">
              Payments are records of money received outside FieldOps. A mistaken entry is voided, never deleted.
              {inv.work_order.status === "closed" && " This job is closed, so its payments are final."}
            </p>
          </Section>
        </div>
      </div>

      <LineDialog invoice={inv} line={editing} onClose={() => setEditing(null)} onSaved={saved} />
      {inv.status === "issued" && <RecordPaymentDialog invoice={inv} open={paying} onClose={() => setPaying(false)} onSaved={saved} />}
      <ReasonDialog
        open={voiding} title={`Void ${inv.reference}`} label="Why is this invoice void?" action="Void invoice"
        onClose={() => setVoiding(false)} onSubmit={(r) => voidInvoice.mutate(r)} busy={voidInvoice.isPending} error={voidInvoice.error}
      />
      <ReasonDialog
        open={voidingPayment !== null} title="Void payment" label="Why is this payment void? (for example: check bounced, entered twice)" action="Void payment"
        onClose={() => setVoidingPayment(null)} onSubmit={(reason) => voidingPayment && voidPayment.mutate({ paymentId: voidingPayment, reason })}
        busy={voidPayment.isPending} error={voidPayment.error}
      />
    </>
  );
}
