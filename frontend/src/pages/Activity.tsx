import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { get, qs } from "../api/client";
import type { AuditEvent, Page } from "../api/types";
import { PageHeader } from "../components/ui/Layout";
import { ErrorState, Loading } from "../components/ui/States";
import { Pager, Table, Td } from "../components/ui/Table";
import { describe } from "../features/Timeline";
import { useOrg } from "../features/session";
import { formatDateTime } from "../lib/format";

const PAGE_SIZE = 50;

export function ActivityPage() {
  const { api, slug } = useOrg();
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: [slug, "audit-events", page],
    queryFn: () => get<Page<AuditEvent>>(api(`audit-events/${qs({ page, page_size: PAGE_SIZE })}`)),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader title="Activity" meta="Every change to customers, estimates, jobs and the team, newest first. This log cannot be edited." />
      {query.isPending ? <Loading /> : query.isError ? <ErrorState error={query.error} onRetry={() => query.refetch()} /> : (
        <>
          <Table label="Activity" head={["When", "Who", "What", "Record"]}>
            {query.data.results.map((e) => (
              <tr key={e.id}>
                <Td className="whitespace-nowrap text-steel">{formatDateTime(e.created_at)}</Td>
                <Td>{e.actor_name}</Td>
                <Td>{describe(e)}</Td>
                <Td className="font-display font-semibold">{e.target_label}</Td>
              </tr>
            ))}
          </Table>
          <Pager page={page} count={query.data.count} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </>
  );
}
