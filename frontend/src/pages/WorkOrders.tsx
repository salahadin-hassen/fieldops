import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { get, qs } from "../api/client";
import type { Member, Page, WorkOrderListItem } from "../api/types";
import { SelectField } from "../components/ui/Field";
import { PageHeader } from "../components/ui/Layout";
import { EmptyState, ErrorState, Loading } from "../components/ui/States";
import { OverdueFlag, PriorityText, WorkOrderStatusBadge } from "../components/ui/Status";
import { Pager, Table, Td } from "../components/ui/Table";
import { useOrg } from "../features/session";
import { formatWindow } from "../lib/format";

const PAGE_SIZE = 25;
const STATUS_FILTERS = [
  ["open", "All open"],
  ["draft", "Needs scheduling"],
  ["scheduled", "Needs a technician"],
  ["assigned,in_progress,on_hold", "In the field"],
  ["awaiting_review", "Awaiting review"],
  ["completed,closed", "Done"],
  ["cancelled", "Cancelled"],
] as const;

export function useTechnicians() {
  const { api, slug } = useOrg();
  return useQuery({
    queryKey: [slug, "members", "technicians"],
    queryFn: () => get<Page<Member>>(api(`members/${qs({ role: "technician", active: "true", page_size: 100 })}`)),
    select: (page) => page.results,
  });
}

export function WorkOrdersPage() {
  const { api, path, slug } = useOrg();
  const [status, setStatus] = useState<string>("open");
  const [technician, setTechnician] = useState("");
  const [page, setPage] = useState(1);
  const technicians = useTechnicians();
  const query = useQuery({
    queryKey: [slug, "work-orders", { status, technician, page }],
    queryFn: () => get<Page<WorkOrderListItem>>(api(`work-orders/${qs({ status, technician, page, page_size: PAGE_SIZE })}`)),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader title="Work orders" meta="Created from approved estimates. Schedule, assign and review them here." />
      <div className="mb-4 grid max-w-xl gap-4 sm:grid-cols-2">
        <SelectField label="Show" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          {STATUS_FILTERS.map(([value, label]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </SelectField>
        <SelectField label="Technician" value={technician} onChange={(e) => { setTechnician(e.target.value); setPage(1); }}>
          <option value="">Anyone</option>
          {technicians.data?.map((m) => (
            <option key={m.id} value={m.id}>{m.user.full_name}</option>
          ))}
        </SelectField>
      </div>
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : query.data.count === 0 ? (
        <EmptyState title="No work orders match">Work orders appear here when an approved estimate is converted.</EmptyState>
      ) : (
        <>
          <Table label="Work orders" head={["Work order", "Customer and site", "Scheduled", "Technician", "Priority", "Status"]}>
            {query.data.results.map((w) => (
              <tr key={w.id} className="hover:bg-paper/70">
                <Td>
                  <Link to={path(`work-orders/${w.id}`)} className="font-display text-[17px] font-semibold hover:underline">
                    {w.reference}
                  </Link>
                  <div>{w.title}</div>
                </Td>
                <Td>
                  {w.customer_name}
                  <div className="text-sm text-steel">{w.location_summary}</div>
                </Td>
                <Td className="whitespace-nowrap">
                  {formatWindow(w.scheduled_start, w.scheduled_end)}
                  {w.is_overdue && <div className="mt-1"><OverdueFlag /></div>}
                </Td>
                <Td>{w.technician?.full_name ?? <span className="text-steel">Unassigned</span>}</Td>
                <Td><PriorityText priority={w.priority} /></Td>
                <Td><WorkOrderStatusBadge status={w.status} label={w.status_display} /></Td>
              </tr>
            ))}
          </Table>
          <Pager page={page} count={query.data.count} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </>
  );
}
