import { zodResolver } from "@hookform/resolvers/zod";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { z } from "zod";
import { ApiError, get, post, qs } from "../api/client";
import type {
  AuditEvent, Customer, Estimate, EstimateSummary, Page, ServiceCategory, ServiceRequest, WorkOrderListItem,
} from "../api/types";
import { Button, ButtonLink } from "../components/ui/Button";
import { SelectField, TextArea, TextField } from "../components/ui/Field";
import { DefinitionList, Dialog, PageHeader, Section, Sheet } from "../components/ui/Layout";
import { EmptyState, ErrorState, Loading, MutationError } from "../components/ui/States";
import { EstimateStatusBadge, PriorityText, RequestStatusBadge, WorkOrderStatusBadge } from "../components/ui/Status";
import { Pager, Table, Td } from "../components/ui/Table";
import { useOrg } from "../features/session";
import { Timeline } from "../features/Timeline";
import { applyServerErrors } from "../lib/forms";
import { formatDateTime, formatMoney } from "../lib/format";

const FILTERS = [
  ["active", "Active"],
  ["converted", "Converted"],
  ["cancelled", "Cancelled"],
  ["", "All"],
] as const;
const PAGE_SIZE = 25;

export function RequestsPage() {
  const { api, path, slug } = useOrg();
  const [status, setStatus] = useState<string>("active");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: [slug, "service-requests", { status, search, page }],
    queryFn: () => get<Page<ServiceRequest>>(api(`service-requests/${qs({ status, search, page, page_size: PAGE_SIZE })}`)),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader title="Service requests" actions={<ButtonLink variant="primary" to={path("requests/new")}>New request</ButtonLink>} />
      <div className="mb-4 flex flex-wrap items-end gap-4">
        <div role="group" aria-label="Filter by status" className="flex rounded-md border border-rule bg-sheet p-0.5">
          {FILTERS.map(([value, label]) => (
            <button
              key={value}
              type="button"
              aria-pressed={status === value}
              onClick={() => {
                setStatus(value);
                setPage(1);
              }}
              className={`rounded px-3 py-1.5 text-sm font-medium ${status === value ? "bg-ink text-white" : "text-steel hover:text-ink"}`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="w-full max-w-xs">
          <TextField
            label="Search"
            type="search"
            placeholder="SR number, title or customer"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
      </div>
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : query.data.count === 0 ? (
        <EmptyState title="No service requests here" action={<Link className="font-semibold underline" to={path("requests/new")}>Record a request</Link>}>
          A request records what the customer reported, before any work is estimated.
        </EmptyState>
      ) : (
        <>
          <Table label="Service requests" head={["Request", "Customer", "Priority", "Status", "Raised"]}>
            {query.data.results.map((r) => (
              <tr key={r.id} className="hover:bg-paper/70">
                <Td>
                  <Link to={path(`requests/${r.id}`)} className="font-display text-[17px] font-semibold hover:underline">
                    {r.reference}
                  </Link>
                  <div>{r.title}</div>
                </Td>
                <Td>
                  {r.customer_detail.name}
                  <div className="text-sm text-steel">{r.location_detail.one_line}</div>
                </Td>
                <Td><PriorityText priority={r.priority} /></Td>
                <Td><RequestStatusBadge status={r.status} label={r.status_display} /></Td>
                <Td className="whitespace-nowrap text-steel">{formatDateTime(r.created_at)}</Td>
              </tr>
            ))}
          </Table>
          <Pager page={page} count={query.data.count} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </>
  );
}

const requestSchema = z.object({
  customer: z.string().uuid("Choose a customer."),
  location: z.string().uuid("Choose a location."),
  category: z.string(),
  priority: z.enum(["low", "normal", "high", "urgent"]),
  title: z.string().trim().min(1, "Summarize the problem in a few words.").max(150),
  description: z.string().trim().min(1, "Describe the problem as the customer reported it."),
});
type RequestValues = z.infer<typeof requestSchema>;

export function NewRequestPage() {
  const { api, path, slug } = useOrg();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [params] = useSearchParams();
  const [formError, setFormError] = useState<unknown>(null);
  const { register, handleSubmit, formState, setError, watch, setValue } = useForm<RequestValues>({
    resolver: zodResolver(requestSchema),
    defaultValues: { customer: params.get("customer") ?? "", location: "", category: "", priority: "normal" },
  });
  const customerId = watch("customer");
  const customers = useQuery({
    queryKey: [slug, "customers", { picker: true }],
    queryFn: () => get<Page<Customer>>(api(`customers/${qs({ page_size: 100 })}`)),
  });
  const categories = useQuery({
    queryKey: [slug, "service-categories"],
    queryFn: () => get<ServiceCategory[]>(api("service-categories/")),
  });
  const selected = customers.data?.results.find((c) => c.id === customerId);
  const create = useMutation({
    mutationFn: (v: RequestValues) => post<ServiceRequest>(api("service-requests/"), { ...v, category: v.category || null }),
    onMutate: () => setFormError(null),
    onSuccess: (sr) => {
      client.invalidateQueries({ queryKey: [slug, "service-requests"] });
      navigate(path(`requests/${sr.id}`));
    },
    onError: (error) => {
      if (!applyServerErrors(error, setError, ["customer", "location", "category", "priority", "title", "description"])) setFormError(error);
    },
  });
  const e = formState.errors;
  if (customers.isPending) return <Loading />;
  if (customers.isError) return <ErrorState error={customers.error} onRetry={() => customers.refetch()} />;
  if (customers.data.count === 0) {
    return (
      <>
        <PageHeader title="New service request" />
        <EmptyState title="Add a customer first" action={<ButtonLink variant="primary" to={path("customers/new")}>New customer</ButtonLink>}>
          Every request belongs to a customer and one of their service locations.
        </EmptyState>
      </>
    );
  }
  return (
    <>
      <PageHeader title="New service request" />
      <form noValidate onSubmit={handleSubmit((v) => create.mutate(v))} className="grid max-w-3xl gap-4 sm:grid-cols-2">
        <SelectField
          label="Customer"
          error={e.customer?.message}
          {...register("customer", { onChange: () => setValue("location", "") })}
        >
          <option value="">Choose a customer</option>
          {customers.data.results.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
              {c.company_name ? ` (${c.company_name})` : ""}
            </option>
          ))}
        </SelectField>
        <SelectField label="Location" disabled={!selected} error={e.location?.message} {...register("location")}>
          <option value="">{selected ? "Choose a location" : "Choose a customer first"}</option>
          {selected?.locations.map((l) => (
            <option key={l.id} value={l.id}>
              {l.label}: {l.one_line}
            </option>
          ))}
        </SelectField>
        <div className="sm:col-span-2">
          <TextField label="Problem summary" placeholder="AC not cooling" error={e.title?.message} {...register("title")} />
        </div>
        <div className="sm:col-span-2">
          <TextArea label="Reported problem" rows={4} error={e.description?.message} {...register("description")} />
        </div>
        <SelectField label="Category" {...register("category")}>
          <option value="">Uncategorized</option>
          {categories.data?.filter((c) => c.is_active).map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </SelectField>
        <SelectField label="Priority" {...register("priority")}>
          <option value="low">Low</option>
          <option value="normal">Normal</option>
          <option value="high">High</option>
          <option value="urgent">Urgent</option>
        </SelectField>
        <div className="sm:col-span-2">
          <MutationError error={formError} />
        </div>
        <div className="flex gap-2 sm:col-span-2">
          <Button type="submit" variant="primary" busy={create.isPending}>
            Create request
          </Button>
          <Button onClick={() => navigate(-1)}>Cancel</Button>
        </div>
      </form>
    </>
  );
}

export function RequestDetailPage() {
  const { id = "" } = useParams();
  const { api, path, slug } = useOrg();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState("");
  const request = useQuery({ queryKey: [slug, "service-request", id], queryFn: () => get<ServiceRequest>(api(`service-requests/${id}/`)) });
  const estimates = useQuery({
    queryKey: [slug, "service-request", id, "estimates"],
    queryFn: () => get<EstimateSummary[]>(api(`service-requests/${id}/estimates/`)),
  });
  const workOrders = useQuery({
    queryKey: [slug, "work-orders", { service_request: id }],
    queryFn: () => get<Page<WorkOrderListItem>>(api(`work-orders/${qs({ service_request: id })}`)),
  });
  const timeline = useQuery({
    queryKey: [slug, "service-request", id, "timeline"],
    queryFn: () => get<AuditEvent[]>(api(`service-requests/${id}/timeline/`)),
  });
  const createEstimate = useMutation({
    mutationFn: () => post<Estimate>(api("estimates/"), { service_request: id }),
    onSuccess: (est) => {
      client.invalidateQueries({ queryKey: [slug] });
      navigate(path(`estimates/${est.id}`));
    },
    onError: (error) => {
      // Another estimate is still open: take the user to it rather than show a dead end.
      if (error instanceof ApiError && error.code === "already_exists" && typeof error.body.existing_id === "string") {
        navigate(path(`estimates/${error.body.existing_id}`));
      }
    },
  });
  const cancel = useMutation({
    mutationFn: () => post<ServiceRequest>(api(`service-requests/${id}/cancel/`), { reason }),
    onSuccess: (data) => {
      client.setQueryData([slug, "service-request", id], data);
      client.invalidateQueries({ queryKey: [slug, "service-request", id, "timeline"] });
      setCancelling(false);
    },
  });

  if (request.isPending) return <Loading />;
  if (request.isError) return <ErrorState error={request.error} onRetry={() => request.refetch()} />;
  const r = request.data;
  const open = ["open", "estimating", "approved"].includes(r.status);
  const live = estimates.data?.find((e) => ["draft", "submitted", "approved"].includes(e.status));

  return (
    <>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            {r.reference} <RequestStatusBadge status={r.status} label={r.status_display} />
          </span>
        }
        meta={r.title}
        actions={
          open && (
            <>
              {live ? (
                <ButtonLink variant="primary" to={path(`estimates/${live.id}`)}>
                  Open {live.reference}
                </ButtonLink>
              ) : (
                <Button variant="primary" busy={createEstimate.isPending} onClick={() => createEstimate.mutate()}>
                  Create estimate
                </Button>
              )}
              <Button variant="danger" onClick={() => setCancelling(true)}>
                Cancel request
              </Button>
            </>
          )
        }
      />
      <MutationError error={createEstimate.error} />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <div>
          <Section title="Reported problem">
            <Sheet className="p-4">
              <p className="whitespace-pre-line">{r.description}</p>
              <div className="mt-4 border-t border-rule pt-4">
                <DefinitionList
                  items={[
                    ["Customer", <Link key="c" className="underline" to={path(`customers/${r.customer}`)}>{r.customer_detail.name}</Link>],
                    ["Location", `${r.location_detail.label}: ${r.location_detail.one_line}`],
                    ["Category", r.category_name ?? "Uncategorized"],
                    ["Priority", <PriorityText key="p" priority={r.priority} />],
                    ["Raised", formatDateTime(r.created_at)],
                    ...(r.cancel_reason ? ([["Cancelled because", r.cancel_reason]] as [string, string][]) : []),
                  ]}
                />
              </div>
            </Sheet>
          </Section>
          <Section title="Estimates">
            {estimates.data && estimates.data.length > 0 ? (
              <Table label="Estimates" head={["Estimate", "Status", "Total"]}>
                {estimates.data.map((e) => (
                  <tr key={e.id}>
                    <Td>
                      <Link to={path(`estimates/${e.id}`)} className="font-semibold hover:underline">
                        {e.reference}
                      </Link>
                    </Td>
                    <Td><EstimateStatusBadge status={e.status} label={e.status[0]!.toUpperCase() + e.status.slice(1)} /></Td>
                    <Td className="tabular-nums">{formatMoney(e.total)}</Td>
                  </tr>
                ))}
              </Table>
            ) : (
              <p className="text-steel">No estimate yet.</p>
            )}
          </Section>
          <Section title="Work orders">
            {workOrders.data && workOrders.data.count > 0 ? (
              <ul className="flex flex-col gap-2">
                {workOrders.data.results.map((w) => (
                  <li key={w.id} className="flex items-center gap-3">
                    <Link to={path(`work-orders/${w.id}`)} className="font-semibold hover:underline">
                      {w.reference}
                    </Link>
                    <WorkOrderStatusBadge status={w.status} label={w.status_display} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-steel">A work order is created once an estimate is approved.</p>
            )}
          </Section>
        </div>
        <Section title="Timeline">
          {timeline.isPending ? <Loading /> : timeline.isError ? <ErrorState error={timeline.error} /> : <Timeline events={timeline.data} />}
        </Section>
      </div>
      <Dialog open={cancelling} onClose={() => setCancelling(false)} title={`Cancel ${r.reference}?`}>
        <p className="mb-4 text-steel">The request closes and its open estimate can no longer be changed. This can't be undone.</p>
        <TextArea label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        <div className="mt-4">
          <MutationError error={cancel.error} />
        </div>
        <div className="mt-4 flex gap-2">
          <Button variant="danger" busy={cancel.isPending} disabled={!reason.trim()} onClick={() => cancel.mutate()}>
            Cancel request
          </Button>
          <Button onClick={() => setCancelling(false)}>Keep request</Button>
        </div>
      </Dialog>
    </>
  );
}
