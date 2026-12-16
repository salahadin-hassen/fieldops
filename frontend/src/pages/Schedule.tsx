import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { ApiError, get, post, qs } from "../api/client";
import type { ScheduleBoard, TimeOff, WorkOrderListItem } from "../api/types";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { Dialog, PageHeader, Section } from "../components/ui/Layout";
import { ErrorState, Loading, MutationError } from "../components/ui/States";
import { useOrg } from "../features/session";
import { formatTimeRange, formatWindow, toLocalInput } from "../lib/format";
import { useTechnicians } from "./WorkOrders";

const DAY_START = 6; // the board shows 06:00–20:00; work outside that is clamped to the edge
const DAY_END = 20;
const HOURS = Array.from({ length: DAY_END - DAY_START }, (_, i) => DAY_START + i);

const isoDate = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const addDays = (d: Date, n: number) => {
  const copy = new Date(d);
  copy.setDate(copy.getDate() + n);
  return copy;
};

/** Left offset and width, as percentages of the visible day, of an interval on `day`. */
export function place(day: Date, startIso: string, endIso: string) {
  const origin = new Date(day);
  origin.setHours(DAY_START, 0, 0, 0);
  const span = (DAY_END - DAY_START) * 3600_000;
  const clamp = (v: number) => Math.min(Math.max(v, 0), span);
  const from = clamp(new Date(startIso).getTime() - origin.getTime());
  const to = clamp(new Date(endIso).getTime() - origin.getTime());
  if (to <= from) return null;
  return { left: (from / span) * 100, width: ((to - from) / span) * 100 };
}

function hourLabel(h: number) {
  const d = new Date();
  d.setHours(h, 0, 0, 0);
  return d.toLocaleTimeString(undefined, { hour: "numeric" });
}

function JobBlock({ wo, day }: { wo: WorkOrderListItem; day: Date }) {
  const { path } = useOrg();
  const box = wo.scheduled_start && wo.scheduled_end ? place(day, wo.scheduled_start, wo.scheduled_end) : null;
  if (!box) return null;
  const live = wo.status === "in_progress" || wo.status === "on_hold";
  return (
    <Link
      to={path(`work-orders/${wo.id}`)}
      style={{ left: `${box.left}%`, width: `${box.width}%` }}
      className={`absolute inset-y-1.5 min-w-0 overflow-hidden rounded-[4px] border px-2 py-1 text-left text-[13px] leading-tight hover:z-10 hover:shadow-md ${
        live ? "border-hivis-deep bg-hivis text-ink" : wo.status === "awaiting_review" || wo.status === "completed" ? "border-st-done/40 bg-st-done/10 text-ink" : "border-ink/25 bg-sheet text-ink"
      }`}
      title={`${wo.reference} ${wo.title}, ${formatTimeRange(wo.scheduled_start, wo.scheduled_end)}`}
    >
      <span className="block truncate font-display text-[15px] font-semibold">{wo.reference}</span>
      <span className="block truncate">{wo.customer_name}</span>
    </Link>
  );
}

function LeaveBlock({ leave, day }: { leave: TimeOff; day: Date }) {
  const box = place(day, leave.starts_at, leave.ends_at);
  if (!box) return null;
  return (
    <div
      style={{
        left: `${box.left}%`,
        width: `${box.width}%`,
        backgroundImage: "repeating-linear-gradient(135deg, rgb(91 107 120 / 0.16) 0 6px, transparent 6px 12px)",
      }}
      className="absolute inset-y-1.5 overflow-hidden rounded-[4px] border border-dashed border-steel/50 px-2 py-1 text-[13px] text-ink-2"
      title={`Time off: ${leave.reason}`}
    >
      <span className="block truncate font-semibold">Off</span>
      <span className="block truncate">{leave.reason}</span>
    </div>
  );
}

function NowLine({ day }: { day: Date }) {
  const now = new Date();
  if (isoDate(now) !== isoDate(day)) return null;
  const box = place(day, now.toISOString(), new Date(now.getTime() + 1).toISOString());
  if (!box) return null;
  return <div aria-hidden className="pointer-events-none absolute inset-y-0 z-20 w-0.5 bg-hivis-deep" style={{ left: `${box.left}%` }} />;
}

function TimeOffDialog({ open, onClose, onSaved, day }: { open: boolean; onClose: () => void; onSaved: () => void; day: Date }) {
  const { api } = useOrg();
  const technicians = useTechnicians();
  const start = new Date(day);
  start.setHours(8, 0, 0, 0);
  const [values, setValues] = useState({ technician: "", starts_at: toLocalInput(start), ends_at: toLocalInput(new Date(start.getTime() + 9 * 3600_000)), reason: "" });
  const add = useMutation({
    mutationFn: () =>
      post<TimeOff>(api("time-off/"), {
        ...values,
        starts_at: new Date(values.starts_at).toISOString(),
        ends_at: new Date(values.ends_at).toISOString(),
      }),
    onSuccess: () => { onSaved(); onClose(); setValues({ ...values, reason: "" }); },
  });
  const fields = add.error instanceof ApiError ? add.error.body.fields : {};
  return (
    <Dialog open={open} onClose={onClose} title="Add time off">
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
        <SelectField label="Technician" value={values.technician} error={fields.technician?.[0]} onChange={(e) => setValues({ ...values, technician: e.target.value })} required>
          <option value="">Choose a technician</option>
          {technicians.data?.map((m) => <option key={m.id} value={m.id}>{m.user.full_name}</option>)}
        </SelectField>
        <div className="grid grid-cols-2 gap-3">
          <TextField label="From" type="datetime-local" value={values.starts_at} onChange={(e) => setValues({ ...values, starts_at: e.target.value })} required />
          <TextField label="Until" type="datetime-local" value={values.ends_at} error={fields.ends_at?.[0]} onChange={(e) => setValues({ ...values, ends_at: e.target.value })} required />
        </div>
        <TextField label="Reason" placeholder="Training, vacation, appointment" value={values.reason} error={fields.reason?.[0]} onChange={(e) => setValues({ ...values, reason: e.target.value })} required />
        <p className="text-sm text-steel">Jobs can't be assigned to this technician during time off.</p>
        {Object.keys(fields).length === 0 && <MutationError error={add.error} />}
        <div className="flex gap-2">
          <Button type="submit" variant="primary" busy={add.isPending} disabled={!values.technician || !values.reason.trim()}>Add time off</Button>
          <Button onClick={onClose}>Back</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function SchedulePage() {
  const { api, path, slug } = useOrg();
  const client = useQueryClient();
  const [day, setDay] = useState(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    return d;
  });
  const [addingLeave, setAddingLeave] = useState(false);
  const key = [slug, "schedule", isoDate(day)];
  const board = useQuery({
    queryKey: key,
    queryFn: () => get<ScheduleBoard>(api(`schedule/${qs({ date: isoDate(day), days: 1 })}`)),
    placeholderData: keepPreviousData,
  });
  const cancelLeave = useMutation({
    mutationFn: (leaveId: string) => post(api(`time-off/${leaveId}/cancel/`)),
    onSuccess: () => client.invalidateQueries({ queryKey: [slug, "schedule"] }),
  });

  const dayLabel = day.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  const isToday = isoDate(day) === isoDate(new Date());

  let body;
  if (board.isPending) body = <Loading />;
  else if (board.isError) body = <ErrorState error={board.error} onRetry={() => board.refetch()} />;
  else {
    const { technicians, work_orders, time_off } = board.data;
    const unassigned = work_orders.filter((w) => !w.technician);
    const rows = technicians.map((t) => ({
      id: t.id,
      name: t.user.full_name,
      jobs: work_orders.filter((w) => w.technician?.id === t.id),
      leave: time_off.filter((l) => l.technician === t.id),
    }));
    body = (
      <>
        <div className="overflow-x-auto rounded-md border border-rule bg-sheet">
          <div className="min-w-[860px]" role="table" aria-label={`Schedule for ${dayLabel}`}>
            <div role="row" className="grid grid-cols-[170px_1fr] border-b border-rule bg-paper/60 text-[12.5px] text-steel">
              <div role="columnheader" className="px-3 py-2 font-semibold">Technician</div>
              <div role="columnheader" className="relative flex">
                {HOURS.map((h) => (
                  <span key={h} className="flex-1 border-l border-rule/70 px-1 py-2 tabular-nums">{hourLabel(h)}</span>
                ))}
              </div>
            </div>
            {rows.length === 0 && (
              <p className="px-4 py-6 text-steel">No active technicians. Add one on the Team page to start dispatching.</p>
            )}
            {rows.map((row) => (
              <div role="row" key={row.id} className="grid grid-cols-[170px_1fr] border-b border-rule/70 last:border-0">
                <div role="rowheader" className="px-3 py-3">
                  <p className="font-semibold leading-tight">{row.name}</p>
                  <p className="text-sm text-steel">{row.jobs.length === 0 ? (row.leave.length ? "Off" : "Free") : `${row.jobs.length} job${row.jobs.length > 1 ? "s" : ""}`}</p>
                </div>
                <div role="cell" className="relative h-[60px]">
                  <div aria-hidden className="absolute inset-0 flex">
                    {HOURS.map((h) => <span key={h} className="flex-1 border-l border-rule/60" />)}
                  </div>
                  {row.leave.map((l) => <LeaveBlock key={l.id} leave={l} day={day} />)}
                  {row.jobs.map((w) => <JobBlock key={w.id} wo={w} day={day} />)}
                  <NowLine day={day} />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="mt-8 grid gap-8 md:grid-cols-2">
          <Section title="Scheduled, no technician">
            {unassigned.length === 0 ? (
              <p className="text-steel">Every job scheduled for this day has a technician.</p>
            ) : (
              <ul className="divide-y divide-rule rounded-md border border-rule bg-sheet">
                {unassigned.map((w) => (
                  <li key={w.id} className="flex items-baseline justify-between gap-3 px-4 py-2.5">
                    <Link className="font-display text-[16px] font-semibold hover:underline" to={path(`work-orders/${w.id}`)}>{w.reference}</Link>
                    <span className="min-w-0 flex-1 truncate">{w.customer_name}</span>
                    <span className="text-sm whitespace-nowrap text-steel">{formatTimeRange(w.scheduled_start, w.scheduled_end)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Section>
          <Section title="Time off">
            {time_off.length === 0 ? (
              <p className="text-steel">Nobody is off on this day.</p>
            ) : (
              <ul className="divide-y divide-rule rounded-md border border-rule bg-sheet">
                {time_off.map((l) => (
                  <li key={l.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                    <span>
                      <span className="font-semibold">{l.technician_name}</span>, {l.reason}
                      <span className="block text-sm text-steel">{formatWindow(l.starts_at, l.ends_at)}</span>
                    </span>
                    <Button variant="ghost" busy={cancelLeave.isPending && cancelLeave.variables === l.id} onClick={() => cancelLeave.mutate(l.id)}>
                      Cancel time off
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            <div className="mt-2"><MutationError error={cancelLeave.error} /></div>
          </Section>
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Schedule"
        meta={dayLabel}
        actions={
          <>
            <Button onClick={() => setDay(addDays(day, -1))} aria-label="Previous day">Previous</Button>
            <Button disabled={isToday} onClick={() => { const d = new Date(); d.setHours(0, 0, 0, 0); setDay(d); }}>Today</Button>
            <Button onClick={() => setDay(addDays(day, 1))} aria-label="Next day">Next</Button>
            <Button variant="primary" onClick={() => setAddingLeave(true)}>Add time off</Button>
          </>
        }
      />
      {body}
      <TimeOffDialog
        open={addingLeave}
        day={day}
        onClose={() => setAddingLeave(false)}
        onSaved={() => client.invalidateQueries({ queryKey: [slug, "schedule"] })}
      />
    </>
  );
}
