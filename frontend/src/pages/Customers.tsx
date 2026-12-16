import { zodResolver } from "@hookform/resolvers/zod";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router";
import { z } from "zod";
import { get, patch, post, qs } from "../api/client";
import type { Customer, Page, ServiceLocation, ServiceRequest, WorkOrderListItem } from "../api/types";
import { Button, ButtonLink } from "../components/ui/Button";
import { TextArea, TextField } from "../components/ui/Field";
import { DefinitionList, Dialog, PageHeader, Section, Sheet } from "../components/ui/Layout";
import { EmptyState, ErrorState, Loading, MutationError } from "../components/ui/States";
import { RequestStatusBadge, WorkOrderStatusBadge } from "../components/ui/Status";
import { Pager, Table, Td } from "../components/ui/Table";
import { useOrg } from "../features/session";
import { applyServerErrors } from "../lib/forms";
import { formatDateTime, formatWindow } from "../lib/format";

const PAGE_SIZE = 25;

export function CustomersPage() {
  const { api, path, slug } = useOrg();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: [slug, "customers", { search, page }],
    queryFn: () => get<Page<Customer>>(api(`customers/${qs({ search, page, page_size: PAGE_SIZE })}`)),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title="Customers"
        actions={
          <ButtonLink variant="primary" to={path("customers/new")}>
            New customer
          </ButtonLink>
        }
      />
      <div className="mb-4 max-w-sm">
        <TextField
          label="Search"
          type="search"
          placeholder="Name, company, email or phone"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
        />
      </div>
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : query.data.count === 0 ? (
        search ? (
          <EmptyState title="No matching customers">Try a different name, email or phone number.</EmptyState>
        ) : (
          <EmptyState title="No customers yet" action={<Link className="font-semibold underline" to={path("customers/new")}>Add your first customer</Link>}>
            Customers hold contact details and the service locations you visit.
          </EmptyState>
        )
      ) : (
        <>
          <Table label="Customers" head={["Name", "Company", "Phone", "Email", "Locations"]}>
            {query.data.results.map((c) => (
              <tr key={c.id} className="hover:bg-paper/70">
                <Td>
                  <Link to={path(`customers/${c.id}`)} className="font-semibold hover:underline">
                    {c.name}
                  </Link>
                </Td>
                <Td>{c.company_name || <span className="text-steel">—</span>}</Td>
                <Td>{c.phone || <span className="text-steel">—</span>}</Td>
                <Td>{c.email || <span className="text-steel">—</span>}</Td>
                <Td>{c.locations.length}</Td>
              </tr>
            ))}
          </Table>
          <Pager page={page} count={query.data.count} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </>
  );
}

const customerSchema = z.object({
  name: z.string().trim().min(1, "Enter the customer's name."),
  company_name: z.string().trim(),
  email: z.union([z.literal(""), z.string().trim().email("Enter a valid email address.")]),
  phone: z.string().trim(),
  notes: z.string(),
  label: z.string().trim().min(1, "Name this location, e.g. Home or Head office."),
  address_line1: z.string().trim().min(1, "Enter the street address."),
  city: z.string().trim().min(1, "Enter the city."),
  postal_code: z.string().trim(),
  access_notes: z.string(),
});
type CustomerValues = z.infer<typeof customerSchema>;

export function NewCustomerPage() {
  const { api, path, slug } = useOrg();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [formError, setFormError] = useState<unknown>(null);
  const { register, handleSubmit, formState, setError } = useForm<CustomerValues>({
    resolver: zodResolver(customerSchema),
    defaultValues: { company_name: "", email: "", phone: "", notes: "", postal_code: "", access_notes: "" },
  });
  const create = useMutation({
    mutationFn: ({ label, address_line1, city, postal_code, access_notes, ...customer }: CustomerValues) =>
      post<Customer>(api("customers/"), {
        ...customer,
        initial_location: { label, address_line1, city, postal_code, access_notes },
      }),
    onMutate: () => setFormError(null),
    onSuccess: (customer) => {
      client.invalidateQueries({ queryKey: [slug, "customers"] });
      navigate(path(`customers/${customer.id}`));
    },
    onError: (error) => {
      if (!applyServerErrors(error, setError, ["name", "company_name", "email", "phone", "notes"])) setFormError(error);
    },
  });
  const e = formState.errors;
  return (
    <>
      <PageHeader title="New customer" />
      <form noValidate onSubmit={handleSubmit((v) => create.mutate(v))} className="grid max-w-3xl gap-8">
        <fieldset className="grid gap-4 sm:grid-cols-2">
          <legend className="mb-3 font-display text-[22px] font-semibold">Contact</legend>
          <TextField label="Name" error={e.name?.message} {...register("name")} />
          <TextField label="Company" hint="Optional" {...register("company_name")} />
          <TextField label="Phone" type="tel" error={e.phone?.message} {...register("phone")} />
          <TextField label="Email" type="email" error={e.email?.message} {...register("email")} />
          <div className="sm:col-span-2">
            <TextArea label="Notes" hint="Internal only. Not shown to the customer." {...register("notes")} />
          </div>
        </fieldset>
        <fieldset className="grid gap-4 sm:grid-cols-2">
          <legend className="mb-3 font-display text-[22px] font-semibold">First service location</legend>
          <TextField label="Location name" placeholder="Home" error={e.label?.message} {...register("label")} />
          <TextField label="Street address" error={e.address_line1?.message} {...register("address_line1")} />
          <TextField label="City" error={e.city?.message} {...register("city")} />
          <TextField label="Postal code" {...register("postal_code")} />
          <div className="sm:col-span-2">
            <TextArea label="Access notes" hint="Gate codes, parking, who to ask for on site." {...register("access_notes")} />
          </div>
        </fieldset>
        <MutationError error={formError} />
        <div className="flex gap-2">
          <Button type="submit" variant="primary" busy={create.isPending}>
            Create customer
          </Button>
          <Button onClick={() => navigate(path("customers"))}>Cancel</Button>
        </div>
      </form>
    </>
  );
}

const locationSchema = z.object({
  label: z.string().trim().min(1, "Name this location."),
  address_line1: z.string().trim().min(1, "Enter the street address."),
  city: z.string().trim().min(1, "Enter the city."),
  postal_code: z.string().trim(),
  access_notes: z.string(),
});
type LocationValues = z.infer<typeof locationSchema>;

function AddLocationDialog({ customer, open, onClose }: { customer: Customer; open: boolean; onClose: () => void }) {
  const { api, slug } = useOrg();
  const client = useQueryClient();
  const [formError, setFormError] = useState<unknown>(null);
  const { register, handleSubmit, formState, setError, reset } = useForm<LocationValues>({
    resolver: zodResolver(locationSchema),
    defaultValues: { postal_code: "", access_notes: "" },
  });
  const add = useMutation({
    mutationFn: (values: LocationValues) => post<ServiceLocation>(api(`customers/${customer.id}/locations/`), values),
    onMutate: () => setFormError(null),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: [slug, "customer", customer.id] });
      reset();
      onClose();
    },
    onError: (error) => {
      if (!applyServerErrors(error, setError, ["label", "address_line1", "city", "postal_code"])) setFormError(error);
    },
  });
  const e = formState.errors;
  return (
    <Dialog open={open} onClose={onClose} title="Add location">
      <form noValidate onSubmit={handleSubmit((v) => add.mutate(v))} className="grid gap-4">
        <TextField label="Location name" error={e.label?.message} {...register("label")} />
        <TextField label="Street address" error={e.address_line1?.message} {...register("address_line1")} />
        <div className="grid grid-cols-2 gap-4">
          <TextField label="City" error={e.city?.message} {...register("city")} />
          <TextField label="Postal code" {...register("postal_code")} />
        </div>
        <TextArea label="Access notes" {...register("access_notes")} />
        <MutationError error={formError} />
        <div className="flex gap-2">
          <Button type="submit" variant="primary" busy={add.isPending}>
            Add location
          </Button>
          <Button onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function CustomerDetailPage() {
  const { id = "" } = useParams();
  const { api, path, slug } = useOrg();
  const client = useQueryClient();
  const [adding, setAdding] = useState(false);
  const customer = useQuery({ queryKey: [slug, "customer", id], queryFn: () => get<Customer>(api(`customers/${id}/`)) });
  const requests = useQuery({
    queryKey: [slug, "service-requests", { customer: id }],
    queryFn: () => get<Page<ServiceRequest>>(api(`service-requests/${qs({ customer: id, page_size: 50 })}`)),
  });
  const workOrders = useQuery({
    queryKey: [slug, "work-orders", { customer: id }],
    queryFn: () => get<Page<WorkOrderListItem>>(api(`work-orders/${qs({ customer: id, page_size: 50 })}`)),
  });
  const archive = useMutation({
    mutationFn: (is_archived: boolean) => patch<Customer>(api(`customers/${id}/`), { is_archived }),
    onSuccess: (data) => {
      client.setQueryData([slug, "customer", id], data);
      client.invalidateQueries({ queryKey: [slug, "customers"] });
    },
  });

  if (customer.isPending) return <Loading />;
  if (customer.isError) return <ErrorState error={customer.error} onRetry={() => customer.refetch()} />;
  const c = customer.data;
  return (
    <>
      <PageHeader
        title={c.name}
        meta={c.is_archived ? "Archived. Hidden from lists and cannot raise new requests." : c.company_name || undefined}
        actions={
          <>
            {!c.is_archived && (
              <ButtonLink variant="primary" to={path(`requests/new?customer=${c.id}`)}>
                New service request
              </ButtonLink>
            )}
            <Button onClick={() => archive.mutate(!c.is_archived)} busy={archive.isPending}>
              {c.is_archived ? "Restore" : "Archive"}
            </Button>
          </>
        }
      />
      <MutationError error={archive.error} />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <div>
          <Section title="Contact">
            <Sheet className="p-4">
              <DefinitionList
                items={[
                  ["Phone", c.phone ? <a href={`tel:${c.phone}`} className="underline">{c.phone}</a> : "—"],
                  ["Email", c.email ? <a href={`mailto:${c.email}`} className="underline">{c.email}</a> : "—"],
                  ["Notes", c.notes || "—"],
                  ["Customer since", formatDateTime(c.created_at)],
                ]}
              />
            </Sheet>
          </Section>
          <Section title="Locations" actions={<Button onClick={() => setAdding(true)}>Add location</Button>}>
            <ul className="flex flex-col gap-2">
              {c.locations.map((l) => (
                <li key={l.id}>
                  <Sheet className="p-4">
                    <p className="font-semibold">{l.label}</p>
                    <p>{l.one_line}</p>
                    {l.access_notes && <p className="mt-1 text-sm text-steel">Access: {l.access_notes}</p>}
                  </Sheet>
                </li>
              ))}
            </ul>
            {c.locations.length === 0 && <EmptyState title="No locations">Add a location before raising a request.</EmptyState>}
          </Section>
        </div>
        <div>
          <Section title="Service requests">
            {requests.isPending ? <Loading /> : requests.isError ? <ErrorState error={requests.error} /> : requests.data.count === 0 ? (
              <p className="text-steel">No requests yet.</p>
            ) : (
              <Table label="Service requests for this customer" head={["Request", "Status", "Raised"]}>
                {requests.data.results.map((r) => (
                  <tr key={r.id}>
                    <Td>
                      <Link to={path(`requests/${r.id}`)} className="font-semibold hover:underline">
                        {r.reference}
                      </Link>{" "}
                      {r.title}
                    </Td>
                    <Td><RequestStatusBadge status={r.status} label={r.status_display} /></Td>
                    <Td className="whitespace-nowrap text-steel">{formatDateTime(r.created_at)}</Td>
                  </tr>
                ))}
              </Table>
            )}
          </Section>
          <Section title="Work orders">
            {workOrders.isPending ? <Loading /> : workOrders.isError ? <ErrorState error={workOrders.error} /> : workOrders.data.count === 0 ? (
              <p className="text-steel">No work orders yet.</p>
            ) : (
              <Table label="Work orders for this customer" head={["Work order", "Status", "Scheduled"]}>
                {workOrders.data.results.map((w) => (
                  <tr key={w.id}>
                    <Td>
                      <Link to={path(`work-orders/${w.id}`)} className="font-semibold hover:underline">
                        {w.reference}
                      </Link>{" "}
                      {w.title}
                    </Td>
                    <Td><WorkOrderStatusBadge status={w.status} label={w.status_display} /></Td>
                    <Td className="text-steel">{formatWindow(w.scheduled_start, w.scheduled_end)}</Td>
                  </tr>
                ))}
              </Table>
            )}
          </Section>
        </div>
      </div>
      <AddLocationDialog customer={c} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}
