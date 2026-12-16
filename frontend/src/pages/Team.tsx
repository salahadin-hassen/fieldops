import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, patch, post, qs } from "../api/client";
import type { Member, Page, Role } from "../api/types";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { PageHeader, Section } from "../components/ui/Layout";
import { ErrorState, Loading, MutationError } from "../components/ui/States";
import { Table, Td } from "../components/ui/Table";
import { useOrg } from "../features/session";

export function TeamPage() {
  const { api, slug, membership } = useOrg();
  const client = useQueryClient();
  const members = useQuery({ queryKey: [slug, "members"], queryFn: () => get<Page<Member>>(api(`members/${qs({ page_size: 100 })}`)) });
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("technician");
  const invalidate = () => client.invalidateQueries({ queryKey: [slug, "members"] });
  const add = useMutation({
    mutationFn: () => post<Member>(api("members/"), { email, role }),
    onSuccess: () => {
      setEmail("");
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
      <Section title="Add a member">
        <form
          className="grid max-w-2xl gap-3 sm:grid-cols-[1fr_180px_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <TextField label="Email of an existing FieldOps account" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <SelectField label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            <option value="technician">Technician</option>
            <option value="manager">Manager</option>
            <option value="owner">Owner</option>
          </SelectField>
          <Button type="submit" variant="primary" busy={add.isPending} disabled={!email}>Add member</Button>
        </form>
        <div className="mt-2 max-w-2xl"><MutationError error={add.error} /></div>
      </Section>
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
