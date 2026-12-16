import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, get, post } from "../api/client";
import type { Me, MyMembership } from "../api/types";
import { Button } from "../components/ui/Button";
import { TextField } from "../components/ui/Field";
import { Loading, MutationError } from "../components/ui/States";
import { meKey, useLogout, useMe } from "../features/session";
import { AuthFrame } from "./Login";

interface Preview {
  organization_name: string; email: string; role: string; invited_by_name: string; expires_at: string; has_account: boolean;
}

const orgHome = (m: MyMembership) => `/o/${m.organization.slug}${m.role === "technician" ? "/my-jobs" : ""}`;

export function InvitePage() {
  const { token = "" } = useParams();
  const me = useMe();
  const client = useQueryClient();
  const navigate = useNavigate();
  const logout = useLogout();
  const preview = useQuery({ queryKey: ["invitation", token], queryFn: () => get<Preview>(`invitations/${token}/`), retry: false });
  const [values, setValues] = useState({ full_name: "", password: "" });

  const joined = (membership: MyMembership) => {
    client.invalidateQueries({ queryKey: meKey });
    navigate(orgHome(membership), { replace: true });
  };
  const accept = useMutation({ mutationFn: () => post<MyMembership>(`invitations/${token}/accept/`), onSuccess: joined });
  const signup = useMutation({
    mutationFn: () => post<Me>("auth/signup/", { ...values, invitation_token: token }),
    onSuccess: (data) => {
      client.setQueryData(meKey, data);
      const membership = data.memberships[0];
      navigate(membership ? orgHome(membership) : "/", { replace: true });
    },
  });

  if (preview.isPending || me.isPending) return <AuthFrame title="Invitation" footer={null}><Loading /></AuthFrame>;
  if (preview.isError) {
    const message = preview.error instanceof ApiError ? preview.error.message : "This invitation could not be loaded.";
    return (
      <AuthFrame title="Invitation not valid" footer={<Link className="font-semibold text-white underline" to="/">Go to FieldOps</Link>}>
        <p>{message}</p>
        <p className="mt-2 text-sm text-steel">Links work once and expire after 7 days.</p>
      </AuthFrame>
    );
  }
  const inv = preview.data;
  const role = inv.role === "technician" ? "a technician" : `a ${inv.role}`;
  const intro = (
    <p className="mb-5">
      <span className="font-semibold">{inv.invited_by_name}</span> invited <span className="font-semibold">{inv.email}</span> to join{" "}
      <span className="font-semibold">{inv.organization_name}</span> as {role}.
    </p>
  );
  const signedIn = me.data;
  const next = encodeURIComponent(`/invite/${token}`);

  if (signedIn && signedIn.user.email.toLowerCase() === inv.email) {
    return (
      <AuthFrame title={`Join ${inv.organization_name}`} footer={null}>
        {intro}
        <MutationError error={accept.error} />
        <Button variant="primary" className="mt-2 w-full" busy={accept.isPending} onClick={() => accept.mutate()}>Accept invitation</Button>
      </AuthFrame>
    );
  }
  if (signedIn) {
    return (
      <AuthFrame title="Wrong account" footer={null}>
        {intro}
        <p className="mb-4">You're signed in as {signedIn.user.email}. Sign out, then open this link again with {inv.email}.</p>
        <Button className="w-full" busy={logout.isPending} onClick={() => logout.mutate()}>Sign out</Button>
      </AuthFrame>
    );
  }
  if (inv.has_account) {
    return (
      <AuthFrame title={`Join ${inv.organization_name}`} footer={null}>
        {intro}
        <Link className="block rounded-md bg-hivis px-3.5 py-2 text-center text-sm font-semibold text-ink" to={`/login?next=${next}&email=${encodeURIComponent(inv.email)}`}>
          Sign in to accept
        </Link>
      </AuthFrame>
    );
  }
  const fields = signup.error instanceof ApiError ? signup.error.body.fields : {};
  return (
    <AuthFrame title={`Join ${inv.organization_name}`} footer={<>Already have an account? <Link className="font-semibold text-white underline" to={`/login?next=${next}`}>Sign in</Link></>}>
      {intro}
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); signup.mutate(); }}>
        <TextField label="Email" value={inv.email} readOnly disabled />
        <TextField label="Your name" autoComplete="name" value={values.full_name} error={fields.full_name?.[0]} onChange={(e) => setValues({ ...values, full_name: e.target.value })} required />
        <TextField label="Password" type="password" autoComplete="new-password" minLength={10} value={values.password} error={fields.password?.[0]} onChange={(e) => setValues({ ...values, password: e.target.value })} required />
        {Object.keys(fields).length === 0 && <MutationError error={signup.error} />}
        <Button type="submit" variant="primary" busy={signup.isPending} disabled={!values.full_name.trim() || values.password.length < 10}>
          Create account and join
        </Button>
      </form>
    </AuthFrame>
  );
}
