import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { get, qs } from "../api/client";
import type { Overview, Page, WorkOrderListItem } from "../api/types";
import { ButtonLink } from "../components/ui/Button";
import { PageHeader, Section } from "../components/ui/Layout";
import { ErrorState, Loading } from "../components/ui/States";
import { OverdueFlag, WorkOrderStatusBadge } from "../components/ui/Status";
import { Table, Td } from "../components/ui/Table";
import { useOrg } from "../features/session";
import { formatTimeRange } from "../lib/format";

/** Work queues: each row is a count of real records and a link to the list that holds them. */
function Queue({ count, label, to }: { count: number; label: string; to: string }) {
  return (
    <li>
      <Link to={to} className="flex items-baseline gap-3 py-2.5 hover:underline">
        <span className={`w-10 text-right font-display text-3xl font-bold tabular-nums ${count === 0 ? "text-steel/50" : ""}`}>{count}</span>
        <span className={count === 0 ? "text-steel" : "font-medium"}>{label}</span>
      </Link>
    </li>
  );
}

export function OverviewPage() {
  const { api, path, slug, membership } = useOrg();
  const overview = useQuery({ queryKey: [slug, "overview"], queryFn: () => get<Overview>(api("overview/")), refetchInterval: 60_000 });
  const today = new Date();
  const iso = today.toISOString().slice(0, 10);
  const schedule = useQuery({
    queryKey: [slug, "work-orders", { today: iso }],
    queryFn: () => get<Page<WorkOrderListItem>>(api(`work-orders/${qs({ scheduled_from: iso, scheduled_to: iso, page_size: 100 })}`)),
  });
  if (overview.isPending) return <Loading />;
  if (overview.isError) return <ErrorState error={overview.error} onRetry={() => overview.refetch()} />;
  const o = overview.data;
  const todays = (schedule.data?.results ?? []).filter((w) => w.status !== "cancelled");
  return (
    <>
      <PageHeader
        title="Today"
        meta={`${membership.organization.name}, ${today.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}`}
        actions={<ButtonLink variant="primary" to={path("requests/new")}>New service request</ButtonLink>}
      />
      <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
        <div>
          <Section title="Needs attention">
            <ul className="divide-y divide-rule border-y border-rule">
              <Queue count={o.work_orders_overdue} label="Overdue jobs" to={path("work-orders")} />
              <Queue count={o.work_orders_awaiting_review} label="Jobs waiting for your review" to={path("work-orders")} />
              <Queue count={o.estimates_ready_to_convert} label="Approved estimates to turn into work orders" to={path("requests")} />
              <Queue count={o.work_orders_unscheduled} label="Work orders to schedule" to={path("work-orders")} />
              <Queue count={o.work_orders_unassigned} label="Scheduled jobs without a technician" to={path("work-orders")} />
              <Queue count={o.requests_open} label="New requests to estimate" to={path("requests")} />
              <Queue count={o.estimates_awaiting_approval} label="Estimates waiting on the customer" to={path("requests")} />
            </ul>
          </Section>
        </div>
        <Section title={`On the schedule today (${todays.length})`}>
          {schedule.isPending ? <Loading /> : todays.length === 0 ? (
            <p className="text-steel">Nothing scheduled today.</p>
          ) : (
            <Table label="Today's schedule" head={["When", "Job", "Technician", "Status"]}>
              {todays.map((w) => (
                <tr key={w.id}>
                  <Td className="whitespace-nowrap">{formatTimeRange(w.scheduled_start, w.scheduled_end)}</Td>
                  <Td>
                    <Link className="font-semibold hover:underline" to={path(`work-orders/${w.id}`)}>{w.reference}</Link> {w.title}
                    <div className="text-sm text-steel">{w.customer_name}</div>
                  </Td>
                  <Td>{w.technician?.full_name ?? <span className="text-steel">Unassigned</span>}</Td>
                  <Td>
                    <WorkOrderStatusBadge status={w.status} label={w.status_display} />
                    {w.is_overdue && <div className="mt-1"><OverdueFlag /></div>}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Section>
      </div>
    </>
  );
}
