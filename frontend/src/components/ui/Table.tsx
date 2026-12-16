import type { ReactNode } from "react";

export function Table({ head, children, label }: { head: ReactNode[]; children: ReactNode; label: string }) {
  return (
    <div className="overflow-x-auto rounded-md border border-rule bg-sheet">
      <table className="w-full border-collapse text-left text-[14.5px]" aria-label={label}>
        <thead>
          <tr className="border-b border-rule bg-paper/60">
            {head.map((h, i) => (
              <th key={i} scope="col" className="px-4 py-2.5 font-semibold whitespace-nowrap text-steel">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="[&>tr]:border-b [&>tr]:border-rule/70 [&>tr:last-child]:border-0">{children}</tbody>
      </table>
    </div>
  );
}

export function Td({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <td className={`px-4 py-3 align-top ${className}`}>{children}</td>;
}

export function Pager({ page, count, pageSize, onPage }: { page: number; count: number; pageSize: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(count / pageSize));
  if (pages <= 1) return null;
  return (
    <nav aria-label="Pagination" className="mt-3 flex items-center justify-end gap-3 text-sm">
      <button type="button" className="font-semibold disabled:opacity-40" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Previous
      </button>
      <span className="text-steel">
        Page {page} of {pages}
      </span>
      <button type="button" className="font-semibold disabled:opacity-40" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        Next
      </button>
    </nav>
  );
}
