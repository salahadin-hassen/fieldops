import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { get, qs } from "../api/client";
import type { Page, WorkOrderListItem } from "../api/types";
import { PageHeader } from "../components/ui/Layout";
import { EmptyState, ErrorState, Loading } from "../components/ui/States";
import { OverdueFlag, PriorityText, WorkOrderStatusBadge } from "../components/ui/Status";
import { useMe, useOrg } from "../features/session";
import { formatWindow } from "../lib/format";

function isToday(iso: string | null) {
  if (!iso) return false;
  return new Date(iso).toDateString() === new Date().toDateString();
}

function JobTicket({ job, now }: { job: WorkOrderListItem; now?: boolean }) {
  const { path } = useOrg();
  return (
    <li>
      <Link
        to={path(`work-orders/${job.id}`)}
        className={`flex overflow-hidden rounded-md border bg-sheet hover:border-steel ${now ? "border-hivis-deep" : "border-rule"}`}
      >
        <span aria-hidden className={`w-2 shrink-0 ${now ? "bg-hivis" : "bg-ink"}`} />
        <span className="min-w-0 flex-1 p-4">
          <span className="flex items-baseline justify-between gap-3">
            <span className="font-display text-2xl font-bold">{job.reference}</span>
            <WorkOrderStatusBadge status={job.status} label={job.status_display} />
          </span>
          <span className="mt-0.5 block font-semibold">{job.title}</span>
          <span className="mt-2 block">{formatWindow(job.scheduled_start, job.scheduled_end)}</span>
          <span className="block text-steel">
            {job.customer_name}, {job.location_summary}
          </span>
          <span className="mt-2 flex items-center gap-2 text-sm">
            <PriorityText priority={job.priority} /> priority {job.is_overdue && <OverdueFlag />}
          </span>
        </span>
      </Link>
    </li>
  );
}

/** Technician workspace. The server only returns jobs assigned to the signed-in technician. */
export function MyJobsPage() {
  const { api, slug } = useOrg();
  const me = useMe();
  const query = useQuery({
    queryKey: [slug, "work-orders", "mine"],
    queryFn: () => get<Page<WorkOrderListItem>>(api(`work-orders/${qs({ status: "assigned,in_progress,on_hold,awaiting_review", page_size: 100 })}`)),
    refetchInterval: 60_000,
  });
  const firstName = me.data?.user.full_name.split(" ")[0];
  if (query.isPending) return <Loading label="Loading your jobs" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  const jobs = query.data.results;
  const active = jobs.filter((j) => j.status === "in_progress" || j.status === "on_hold");
  const today = jobs.filter((j) => j.status === "assigned" && isToday(j.scheduled_start));
  const upcoming = jobs.filter((j) => j.status === "assigned" && !isToday(j.scheduled_start));
  const review = jobs.filter((j) => j.status === "awaiting_review");

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="My jobs" meta={firstName ? `Signed in as ${firstName}` : undefined} />
      {jobs.length === 0 && (
        <EmptyState title="No jobs assigned to you">When a dispatcher assigns you work, it shows up here.</EmptyState>
      )}
      {active.length > 0 && (
        <section className="mb-8" aria-labelledby="now">
          <h2 id="now" className="mb-3 font-display text-[22px] font-semibold">Working on now</h2>
          <ul className="flex flex-col gap-3">{active.map((j) => <JobTicket key={j.id} job={j} now />)}</ul>
        </section>
      )}
      {today.length > 0 && (
        <section className="mb-8" aria-labelledby="today">
          <h2 id="today" className="mb-3 font-display text-[22px] font-semibold">Today</h2>
          <ul className="flex flex-col gap-3">{today.map((j) => <JobTicket key={j.id} job={j} />)}</ul>
        </section>
      )}
      {upcoming.length > 0 && (
        <section className="mb-8" aria-labelledby="upcoming">
          <h2 id="upcoming" className="mb-3 font-display text-[22px] font-semibold">Coming up</h2>
          <ul className="flex flex-col gap-3">{upcoming.map((j) => <JobTicket key={j.id} job={j} />)}</ul>
        </section>
      )}
      {review.length > 0 && (
        <section className="mb-8" aria-labelledby="review">
          <h2 id="review" className="mb-3 font-display text-[22px] font-semibold">Waiting for review</h2>
          <ul className="flex flex-col gap-3">{review.map((j) => <JobTicket key={j.id} job={j} />)}</ul>
        </section>
      )}
    </div>
  );
}
