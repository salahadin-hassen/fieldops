import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, patch, post, qs } from "../api/client";
import type { Invitation, Member, Page, Role } from "../api/types";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { PageHeader, Section } from "../components/ui/Layout";
import { ErrorState, Loading, MutationError } from "../components/ui/States";
import { Table, Td } from "../components/ui/Table";
import { useOrg } from "../features/session";
import { formatDateTime } from "../lib/format";

export function TeamPage() {
  const { api, slug, membership } = useOrg();
  const client = useQueryClient();
  const members = useQuery({ queryKey: [slug, "members"], queryFn: () => get<Page<Member>>(api(`members/${qs({ page_size: 100 })}`)) });
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("technician");
  const [lastLink, setLastLink] = useState<Invitation | null>(null);
  const invitations = useQuery({
    queryKey: [slug, "invitations"],
    queryFn: () => get<Page<Invitation>>(api(`invitations/${qs({ page_size: 50 })}`)),
  });
  const invalidate = () => {
    client.invalidateQueries({ queryKey: [slug, "members"] });
    client.invalidateQueries({ queryKey: [slug, "invitations"] });
  };
  const invite = useMutation({
    mutationFn: () => post<Invitation>(api("invitations/"), { email, role }),
    onSuccess: (inv) => {
      setEmail("");
      setLastLink(inv);
      invalidate();
    },
  });
  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "resend" | "revoke" }) => post<Invitation>(api(`invitations/${id}/${action}/`)),
    onSuccess: (inv, { action }) => {
      if (action === "resend") setLastLink(inv);
      else if (lastLink?.id === inv.id) setLastLink(null);
      invalidate();
    },
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<Pick<Member, "role" | "is_active">> }) => patch<Member>(api(`members/${id}/`), body),
    onSuccess: invalidate,
  });
  if (members.isPending) return <Loading />;
  if (members.isError) return <ErrorState error={members.error} onRetry={() => members.refetch()} />;
  return (
    <>
      <PageHeader title="Team" meta="Owners manage the team and settings. Managers run dispatch. Technicians see only their own jobs." />
      <Section title="Invite someone">
        <form
          className="grid max-w-2xl gap-3 sm:grid-cols-[1fr_180px_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            invite.mutate();
          }}
        >
          <TextField label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <SelectField label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            <option value="technician">Technician</option>
            <option value="manager">Manager</option>
            <option value="owner">Owner</option>
          </SelectField>
          <Button type="submit" variant="primary" busy={invite.isPending} disabled={!email}>Send invitation</Button>
        </form>
        <div className="mt-2 max-w-2xl"><MutationError error={invite.error} /></div>
        {lastLink?.invite_url && (
          <div role="status" className="mt-3 max-w-2xl rounded-md border border-rule bg-sheet p-3">
            <p className="text-sm">
              Invitation sent to <span className="font-semibold">{lastLink.email}</span>. You can also share this link with them directly. It works once and only for that email, and it isn't shown again.
            </p>
            <div className="mt-2 flex gap-2">
              <input aria-label="Invitation link" readOnly value={lastLink.invite_url} className="min-w-0 flex-1 rounded border border-rule bg-paper px-2 py-1 text-sm" onFocus={(e) => e.target.select()} />
              <Button onClick={() => navigator.clipboard?.writeText(lastLink.invite_url ?? "")}>Copy link</Button>
            </div>
          </div>
        )}
      </Section>
      {invitations.data && invitations.data.results.some((i) => i.status === "pending" || i.status === "expired") && (
        <Section title="Invitations">
          <MutationError error={act.error} />
          <Table label="Invitations" head={["Email", "Role", "Status", "Sent", ""]}>
            {invitations.data.results
              .filter((i) => i.status === "pending" || i.status === "expired")
              .map((i) => (
                <tr key={i.id}>
                  <Td className="font-semibold">{i.email}</Td>
                  <Td className="capitalize">{i.role}</Td>
                  <Td>{i.status === "expired" ? <span className="text-st-stopped">Expired</span> : `Expires ${formatDateTime(i.expires_at)}`}</Td>
                  <Td className="text-sm text-steel">{formatDateTime(i.created_at)} by {i.invited_by_name}{i.sent_count > 1 && `, sent ${i.sent_count}×`}</Td>
                  <Td className="text-right whitespace-nowrap">
                    <Button variant="ghost" busy={act.isPending && act.variables?.id === i.id && act.variables.action === "resend"} onClick={() => act.mutate({ id: i.id, action: "resend" })} aria-label={`Resend invitation to ${i.email}`}>Resend</Button>
                    <Button variant="ghost" busy={act.isPending && act.variables?.id === i.id && act.variables.action === "revoke"} onClick={() => act.mutate({ id: i.id, action: "revoke" })} aria-label={`Revoke invitation to ${i.email}`}>Revoke</Button>
                  </Td>
                </tr>
              ))}
          </Table>
        </Section>
      )}
      <Section title="Members">
        <MutationError error={update.error} />
        <Table label="Members" head={["Name", "Email", "Role", "Access"]}>
          {members.data.results.map((m) => (
            <tr key={m.id} className={m.is_active ? "" : "text-steel"}>
              <Td className="font-semibold">{m.user.full_name}{m.id === membership.id && <span className="font-normal text-steel"> (you)</span>}</Td>
              <Td>{m.user.email}</Td>
              <Td>
                <label className="sr-only" htmlFor={`role-${m.id}`}>Role for {m.user.full_name}</label>
                <select
                  id={`role-${m.id}`}
                  className="rounded border border-rule bg-sheet px-2 py-1"
                  value={m.role}
                  onChange={(e) => update.mutate({ id: m.id, body: { role: e.target.value as Role } })}
                >
                  <option value="owner">Owner</option>
                  <option value="manager">Manager</option>
                  <option value="technician">Technician</option>
                </select>
              </Td>
              <Td>
                <button
                  type="button"
                  className="text-sm font-semibold underline"
                  onClick={() => update.mutate({ id: m.id, body: { is_active: !m.is_active } })}
                >
                  {m.is_active ? "Remove access" : "Restore access"}
                </button>
              </Td>
            </tr>
          ))}
        </Table>
      </Section>
    </>
  );
}
