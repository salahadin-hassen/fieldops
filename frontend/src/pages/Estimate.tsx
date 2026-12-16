import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router";
import { z } from "zod";
import { ApiError, del, get, patch, post } from "../api/client";
import type { Estimate, WorkOrder } from "../api/types";
import { Button, ButtonLink } from "../components/ui/Button";
import { SelectField, TextArea, TextField } from "../components/ui/Field";
import { Dialog, PageHeader, Section, Sheet } from "../components/ui/Layout";
import { ErrorState, Loading, MutationError } from "../components/ui/States";
import { EstimateStatusBadge } from "../components/ui/Status";
import { Table, Td } from "../components/ui/Table";
import { useOrg } from "../features/session";
import { applyServerErrors } from "../lib/forms";
import { formatDateTime, formatMoney } from "../lib/format";

const decimal = (label: string) =>
  z.string().trim().regex(/^\d+(\.\d{1,2})?$/, `${label}: use a number with up to 2 decimals.`);

const lineSchema = z.object({
  kind: z.enum(["labor", "material"]),
  description: z.string().trim().min(1, "Describe the line."),
  quantity: decimal("Quantity").refine((v) => Number(v) > 0, "Quantity must be more than zero."),
  unit_price: decimal("Price"),
});
type LineValues = z.infer<typeof lineSchema>;

function AddLineForm({ estimate, onSaved }: { estimate: Estimate; onSaved: (e: Estimate) => void }) {
  const { api } = useOrg();
  const [formError, setFormError] = useState<unknown>(null);
  const { register, handleSubmit, formState, setError, reset } = useForm<LineValues>({
    resolver: zodResolver(lineSchema),
    defaultValues: { kind: "labor", description: "", quantity: "1", unit_price: "" },
  });
  const add = useMutation({
    mutationFn: (v: LineValues) => post<Estimate>(api(`estimates/${estimate.id}/lines/`), v),
    onMutate: () => setFormError(null),
    onSuccess: (data) => {
      onSaved(data);
      reset();
    },
    onError: (error) => {
      if (!applyServerErrors(error, setError, ["kind", "description", "quantity", "unit_price"])) setFormError(error);
    },
  });
  const e = formState.errors;
  return (
    <form
      noValidate
      aria-label="Add line"
      onSubmit={handleSubmit((v) => add.mutate(v))}
      className="grid gap-3 border-t border-rule bg-paper/50 p-4 sm:grid-cols-[130px_1fr_110px_130px_auto] sm:items-start"
    >
      <SelectField label="Type" {...register("kind")}>
        <option value="labor">Labor</option>
        <option value="material">Material</option>
      </SelectField>
      <TextField label="Description" error={e.description?.message} {...register("description")} />
      <TextField label="Qty / hours" inputMode="decimal" error={e.quantity?.message} {...register("quantity")} />
      <TextField label="Unit price" inputMode="decimal" error={e.unit_price?.message} {...register("unit_price")} />
      <div className="sm:pt-6">
        <Button type="submit" busy={add.isPending}>
          Add line
        </Button>
      </div>
      <div className="sm:col-span-5">
        <MutationError error={formError} />
      </div>
    </form>
  );
}

export function EstimatePage() {
  const { id = "" } = useParams();
  const { api, path, slug } = useOrg();
  const client = useQueryClient();
  const navigate = useNavigate();
  const key = [slug, "estimate", id];
  const estimate = useQuery({ queryKey: key, queryFn: () => get<Estimate>(api(`estimates/${id}/`)) });
  const [deciding, setDeciding] = useState<"approve" | "reject" | null>(null);
  const [decision, setDecision] = useState({ decided_by_name: "", method: "phone", reason: "" });

  const saved = (data: Estimate) => {
    client.setQueryData(key, data);
    client.invalidateQueries({ queryKey: [slug, "service-request", data.service_request] });
    client.invalidateQueries({ queryKey: [slug, "overview"] });
  };
  const action = useMutation({
    mutationFn: ({ name, body }: { name: string; body?: object }) => post<Estimate>(api(`estimates/${id}/${name}/`), body ?? {}),
    onSuccess: (data, { name }) => {
      if (name === "revise") {
        client.invalidateQueries({ queryKey: [slug] });
        navigate(path(`estimates/${data.id}`));
        return;
      }
      saved(data);
      setDeciding(null);
    },
  });
  const convert = useMutation({
    mutationFn: () => post<WorkOrder>(api(`estimates/${id}/convert/`)),
    onSuccess: (wo) => {
      client.invalidateQueries({ queryKey: [slug] });
      navigate(path(`work-orders/${wo.id}`));
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "already_exists" && typeof error.body.existing_id === "string") {
        navigate(path(`work-orders/${error.body.existing_id}`));
      }
    },
  });
  const removeLine = useMutation({
    mutationFn: (lineId: string) => del<Estimate>(api(`estimates/${id}/lines/${lineId}/`)),
    onSuccess: saved,
  });
  const settings = useMutation({
    mutationFn: (body: { tax_rate?: string; notes?: string }) => patch<Estimate>(api(`estimates/${id}/`), body),
    onSuccess: saved,
  });

  if (estimate.isPending) return <Loading />;
  if (estimate.isError) return <ErrorState error={estimate.error} onRetry={() => estimate.refetch()} />;
  const est = estimate.data;
  const draft = est.status === "draft";
  const canRevise = ["submitted", "rejected", "approved"].includes(est.status) && !est.work_order;

  return (
    <>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            {est.reference} <EstimateStatusBadge status={est.status} label={est.status_display} />
          </span>
        }
        meta={
          <>
            For <Link className="underline" to={path(`requests/${est.service_request}`)}>{est.service_request_reference}</Link>,{" "}
            {est.customer.name}
          </>
        }
        actions={
          <>
            {draft && (
              <Button variant="primary" disabled={est.lines.length === 0} busy={action.isPending} onClick={() => action.mutate({ name: "submit" })}>
                Send for approval
              </Button>
            )}
            {est.status === "submitted" && (
              <>
                <Button variant="primary" onClick={() => setDeciding("approve")}>Record approval</Button>
                <Button onClick={() => setDeciding("reject")}>Record rejection</Button>
                <Button variant="ghost" busy={action.isPending} onClick={() => action.mutate({ name: "withdraw" })}>
                  Withdraw to edit
                </Button>
              </>
            )}
            {est.status === "approved" && !est.work_order && (
              <Button variant="primary" busy={convert.isPending} onClick={() => convert.mutate()}>
                Create work order
              </Button>
            )}
            {est.work_order && (
              <ButtonLink to={path(`work-orders/${est.work_order.id}`)}>Open {est.work_order.reference}</ButtonLink>
            )}
            {canRevise && (
              <Button busy={action.isPending} onClick={() => action.mutate({ name: "revise" })}>
                Revise
              </Button>
            )}
          </>
        }
      />
      <div className="mb-4 flex flex-col gap-2">
        <MutationError error={action.error} />
        <MutationError error={convert.error} />
        <MutationError error={removeLine.error} />
        {!draft && est.status !== "superseded" && (
          <p className="text-steel">
            {est.status === "approved"
              ? "Approved estimates are locked. Revise to change the scope; the approval stays on record."
              : "Only drafts can be edited."}
          </p>
        )}
        {est.status === "superseded" && <p className="text-steel">A newer version of this estimate replaced this one. It is kept for the record.</p>}
      </div>

      <Section title="Lines">
        <Sheet className="overflow-hidden">
          {est.lines.length === 0 ? (
            <p className="p-4 text-steel">No lines yet. Add labor and materials below.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[14.5px]" aria-label="Estimate lines">
                <thead>
                  <tr className="border-b border-rule text-steel">
                    <th className="px-4 py-2.5 font-semibold">Type</th>
                    <th className="px-4 py-2.5 font-semibold">Description</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Qty</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Unit price</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Amount</th>
                    {draft && <th className="px-4 py-2.5"><span className="sr-only">Remove</span></th>}
                  </tr>
                </thead>
                <tbody>
                  {est.lines.map((l) => (
                    <tr key={l.id} className="border-b border-rule/70">
                      <Td className="capitalize text-steel">{l.kind}</Td>
                      <Td>{l.description}</Td>
                      <Td className="text-right tabular-nums">{l.quantity}</Td>
                      <Td className="text-right tabular-nums">{formatMoney(l.unit_price)}</Td>
                      <Td className="text-right font-medium tabular-nums">{formatMoney(l.total)}</Td>
                      {draft && (
                        <Td className="text-right">
                          <button
                            type="button"
                            className="text-sm text-st-stopped underline"
                            aria-label={`Remove ${l.description}`}
                            onClick={() => removeLine.mutate(l.id)}
                          >
                            Remove
                          </button>
                        </Td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <dl className="ml-auto grid max-w-xs grid-cols-2 gap-x-6 gap-y-1 p-4 text-right tabular-nums" aria-label="Totals">
            <dt className="text-steel">Labor</dt><dd>{formatMoney(est.totals.labor)}</dd>
            <dt className="text-steel">Materials</dt><dd>{formatMoney(est.totals.materials)}</dd>
            <dt className="text-steel">Tax ({Number(est.tax_rate)}%)</dt><dd>{formatMoney(est.totals.tax)}</dd>
            <dt className="border-t border-rule pt-1 font-display text-lg font-semibold">Total</dt>
            <dd className="border-t border-rule pt-1 font-display text-lg font-semibold" data-testid="estimate-total">
              {formatMoney(est.totals.total)}
            </dd>
          </dl>
          {draft && <AddLineForm estimate={est} onSaved={saved} />}
        </Sheet>
      </Section>

      {draft && (
        <Section title="Terms">
          <div className="grid max-w-2xl gap-4 sm:grid-cols-[160px_1fr]">
            <TextField
              label="Tax rate (%)"
              inputMode="decimal"
              defaultValue={est.tax_rate}
              onBlur={(e) => e.target.value !== est.tax_rate && settings.mutate({ tax_rate: e.target.value })}
            />
            <TextArea
              label="Notes for the customer"
              defaultValue={est.notes}
              hint="Scope, exclusions, how long the price is valid."
              onBlur={(e) => e.target.value !== est.notes && settings.mutate({ notes: e.target.value })}
            />
          </div>
          <div className="mt-2"><MutationError error={settings.error} /></div>
        </Section>
      )}
      {!draft && est.notes && (
        <Section title="Notes for the customer">
          <p className="whitespace-pre-line">{est.notes}</p>
        </Section>
      )}

      <Section title="Decisions">
        {est.decisions.length === 0 ? (
          <p className="text-steel">No decision recorded yet.</p>
        ) : (
          <Table label="Decisions" head={["Outcome", "Decided by", "Method", "Total agreed", "Recorded"]}>
            {est.decisions.map((d) => (
              <tr key={d.id}>
                <Td className="capitalize font-semibold">{d.outcome}{d.reason && <div className="font-normal normal-case text-steel">“{d.reason}”</div>}</Td>
                <Td>{d.decided_by_name}</Td>
                <Td className="capitalize">{d.method.replace("_", " ")}</Td>
                <Td className="tabular-nums">{formatMoney(d.total_at_decision)}</Td>
                <Td className="text-steel">{d.recorded_by.full_name}, {formatDateTime(d.recorded_at)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Section>

      <Dialog
        open={deciding !== null}
        onClose={() => setDeciding(null)}
        title={deciding === "approve" ? "Record the customer's approval" : "Record the customer's rejection"}
      >
        <form
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            action.mutate({ name: deciding ?? "approve", body: decision });
          }}
        >
          <p className="text-steel">
            Total: <span className="font-semibold text-ink">{formatMoney(est.totals.total)}</span>. This is stored with the decision as evidence.
          </p>
          <TextField
            label="Customer contact who decided"
            required
            value={decision.decided_by_name}
            onChange={(e) => setDecision({ ...decision, decided_by_name: e.target.value })}
          />
          <SelectField label="How" value={decision.method} onChange={(e) => setDecision({ ...decision, method: e.target.value })}>
            <option value="phone">Phone</option>
            <option value="email">Email</option>
            <option value="in_person">In person</option>
            <option value="signed_document">Signed document</option>
          </SelectField>
          {deciding === "reject" && (
            <TextArea label="Reason" required value={decision.reason} onChange={(e) => setDecision({ ...decision, reason: e.target.value })} />
          )}
          <MutationError error={action.error} />
          <div className="flex gap-2">
            <Button
              type="submit"
              variant={deciding === "approve" ? "primary" : "danger"}
              busy={action.isPending}
              disabled={!decision.decided_by_name.trim() || (deciding === "reject" && !decision.reason.trim())}
            >
              {deciding === "approve" ? "Record approval" : "Record rejection"}
            </Button>
            <Button onClick={() => setDeciding(null)}>Cancel</Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}
