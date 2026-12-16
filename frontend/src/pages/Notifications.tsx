import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { get, post, qs } from "../api/client";
import type { Notification, Page } from "../api/types";
import { Button } from "../components/ui/Button";
import { PageHeader } from "../components/ui/Layout";
import { EmptyState, ErrorState, Loading, MutationError } from "../components/ui/States";
import { NotificationStatusBadge } from "../components/ui/Status";
import { Pager, Table, Td } from "../components/ui/Table";
import { useOrg } from "../features/session";
import { formatDateTime, formatRelative } from "../lib/format";

const PAGE_SIZE = 25;
const FILTERS = [
  ["failed", "Failed"],
  ["pending", "Queued"],
  ["sent", "Sent"],
  ["not_sent", "Not sent"],
  ["", "All"],
] as const;

const TARGET_PATH: Record<string, string> = { workorder: "work-orders", invoice: "invoices", estimate: "estimates" };

export function NotificationsPage() {
  const { api, path, slug } = useOrg();
  const client = useQueryClient();
  const [status, setStatus] = useState<string>("failed");
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: [slug, "notifications", { status, page }],
    queryFn: () => get<Page<Notification>>(api(`notifications/${qs({ status, page, page_size: PAGE_SIZE })}`)),
    placeholderData: keepPreviousData,
  });
  const retry = useMutation({
    mutationFn: (id: string) => post<Notification>(api(`notifications/${id}/retry/`)),
    onSuccess: () => client.invalidateQueries({ queryKey: [slug, "notifications"] }),
  });

  return (
    <>
      <PageHeader
        title="Notifications"
        meta="Emails FieldOps sends when work is assigned, submitted, sent back, or invoiced. Failed sends are retried automatically up to five times."
      />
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
      <div className="mb-3"><MutationError error={retry.error} /></div>
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : query.data.count === 0 ? (
        <EmptyState title={status === "failed" ? "No failed notifications" : "Nothing here"}>
          {status === "failed" ? "Every email that FieldOps tried to send went out, or is still being retried." : "Notifications appear as work moves through the system."}
        </EmptyState>
      ) : (
        <>
          <Table label="Notifications" head={["Message", "To", "Status", "Attempts", ""]}>
            {query.data.results.map((n) => {
              const target = TARGET_PATH[n.target_type];
              return (
                <tr key={n.id}>
                  <Td>
                    {target ? <Link className="font-semibold hover:underline" to={path(`${target}/${n.target_id}`)}>{n.subject}</Link> : <span className="font-semibold">{n.subject}</span>}
                    <div className="text-sm text-steel">{n.kind_display}, {formatDateTime(n.created_at)}</div>
                  </Td>
                  <Td className="break-all">{n.recipient_email}</Td>
                  <Td>
                    <NotificationStatusBadge status={n.status} />
                    {n.status === "sent" && n.sent_at && <div className="mt-1 text-sm text-steel">{formatRelative(n.sent_at)}</div>}
                    {n.status === "pending" && n.attempts > 0 && <div className="mt-1 text-sm text-steel">Next try {formatDateTime(n.next_attempt_at)}</div>}
                  </Td>
                  <Td className="tabular-nums">
                    {n.attempts}
                    {n.last_error && n.status !== "sent" && <div className="max-w-[22ch] truncate text-sm text-st-stopped" title={n.last_error}>{n.last_error}</div>}
                  </Td>
                  <Td className="text-right">
                    {n.status === "failed" && (
                      <Button busy={retry.isPending && retry.variables === n.id} onClick={() => retry.mutate(n.id)}>Retry send</Button>
                    )}
                  </Td>
                </tr>
              );
            })}
          </Table>
          <Pager page={page} count={query.data.count} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </>
  );
}
