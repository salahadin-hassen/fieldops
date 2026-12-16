import { Link, Navigate } from "react-router";
import { Loading } from "../components/ui/States";
import { useMe } from "../features/session";
import { AuthFrame } from "./Login";

export function OrgPickerPage() {
  const me = useMe();
  if (me.isPending) return <Loading />;
  if (!me.data) return <Navigate to="/login" replace />;
  return (
    <AuthFrame title="Choose an organization" footer={`Signed in as ${me.data.user.email}`}>
      {me.data.memberships.length === 0 ? (
        <p className="text-steel">You are not a member of any organization yet. Ask an owner to add you.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-rule">
          {me.data.memberships.map((m) => (
            <li key={m.id}>
              <Link
                to={m.role === "technician" ? `/o/${m.organization.slug}/my-jobs` : `/o/${m.organization.slug}`}
                className="flex items-center justify-between py-3 font-medium hover:underline"
              >
                {m.organization.name}
                <span className="text-sm text-steel capitalize">{m.role}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </AuthFrame>
  );
}
