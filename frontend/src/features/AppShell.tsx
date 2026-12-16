import { Suspense } from "react";
import { NavLink, Navigate, Outlet, useNavigate, useParams } from "react-router";
import { ErrorState, Loading } from "../components/ui/States";
import { OrgProvider, useLogout, useMe, useOrg } from "./session";

const link = ({ isActive }: { isActive: boolean }) =>
  `block rounded-md px-3 py-2 font-medium transition-colors ${
    isActive ? "bg-white/12 text-white" : "text-white/72 hover:bg-white/6 hover:text-white"
  }`;

function Nav() {
  const { path, isManager, isOwner } = useOrg();
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {isManager && (
        <NavLink to={path()} end className={link}>
          Today
        </NavLink>
      )}
      {isManager && <NavLink to={path("requests")} className={link}>Service requests</NavLink>}
      {isManager && <NavLink to={path("schedule")} className={link}>Schedule</NavLink>}
      {isManager && <NavLink to={path("work-orders")} className={link}>Work orders</NavLink>}
      {isManager && <NavLink to={path("invoices")} className={link}>Invoices</NavLink>}
      {isManager && <NavLink to={path("customers")} className={link}>Customers</NavLink>}
      {!isManager && <NavLink to={path("my-jobs")} className={link}>My jobs</NavLink>}
      {isManager && <NavLink to={path("activity")} className={link}>Activity</NavLink>}
      {isManager && <NavLink to={path("notifications")} className={link}>Notifications</NavLink>}
      {isOwner && <NavLink to={path("team")} className={link}>Team</NavLink>}
    </nav>
  );
}

function OrgSwitcher() {
  const { data: me } = useMe();
  const { slug, membership } = useOrg();
  const navigate = useNavigate();
  if (!me || me.memberships.length < 2) {
    return <p className="font-display text-lg leading-tight font-semibold text-white">{membership.organization.name}</p>;
  }
  return (
    <label className="block">
      <span className="sr-only">Organization</span>
      <select
        value={slug}
        onChange={(e) => navigate(`/o/${e.target.value}`)}
        className="w-full rounded-md border border-white/20 bg-ink-2 px-2 py-1.5 font-display text-lg font-semibold text-white"
      >
        {me.memberships.map((m) => (
          <option key={m.id} value={m.organization.slug}>
            {m.organization.name}
          </option>
        ))}
      </select>
    </label>
  );
}

function Shell() {
  const { data: me } = useMe();
  const logout = useLogout();
  const navigate = useNavigate();
  const { role } = useOrg();
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[232px_1fr]">
      <aside className="bg-ink px-4 py-4 text-white md:sticky md:top-0 md:flex md:h-dvh md:flex-col md:py-6">
        <div className="flex items-center justify-between gap-3 md:mb-8 md:block">
          <div className="flex items-center gap-2 md:mb-5">
            <span aria-hidden className="grid size-7 place-items-center rounded bg-hivis font-display text-lg font-bold text-ink">F</span>
            <span className="font-display text-xl font-semibold tracking-wide">FieldOps</span>
          </div>
          <div className="min-w-0 flex-1 md:flex-none">
            <OrgSwitcher />
          </div>
        </div>
        <div className="mt-3 md:mt-0 md:flex-1">
          <Nav />
        </div>
        <div className="mt-4 hidden border-t border-white/12 pt-4 text-sm md:block">
          <p className="font-medium">{me?.user.full_name}</p>
          <p className="text-white/60 capitalize">{role}</p>
          <button
            type="button"
            className="mt-2 text-white/80 underline-offset-2 hover:underline"
            onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/login") })}
          >
            Sign out
          </button>
        </div>
      </aside>
      <main className="mx-auto w-full max-w-[1180px] px-4 py-6 md:px-10 md:py-9">
        <Suspense fallback={<Loading />}>
          <Outlet />
        </Suspense>
        <button
          type="button"
          className="mt-10 text-sm text-steel underline md:hidden"
          onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/login") })}
        >
          Sign out ({me?.user.full_name})
        </button>
      </main>
    </div>
  );
}

/** Resolves /o/:slug against the signed-in user's memberships. The server checks again on every call. */
export function OrgRoute() {
  const { slug } = useParams();
  const me = useMe();
  if (me.isPending) return <Loading />;
  if (me.isError) return <div className="p-8"><ErrorState error={me.error} onRetry={() => me.refetch()} /></div>;
  if (!me.data) return <Navigate to="/login" replace />;
  const membership = me.data.memberships.find((m) => m.organization.slug === slug);
  if (!membership) {
    return (
      <div className="mx-auto max-w-lg p-8">
        <ErrorState error={new Error()} />
        <p className="mt-3 text-steel">
          You are not a member of this organization. <a className="font-semibold underline" href="/">Choose another</a>.
        </p>
      </div>
    );
  }
  return (
    <OrgProvider membership={membership}>
      <Shell />
    </OrgProvider>
  );
}

export function HomeRedirect() {
  const me = useMe();
  if (me.isPending) return <Loading />;
  if (!me.data) return <Navigate to="/login" replace />;
  const [only] = me.data.memberships;
  if (me.data.memberships.length === 1 && only) {
    return <Navigate to={only.role === "technician" ? `/o/${only.organization.slug}/my-jobs` : `/o/${only.organization.slug}`} replace />;
  }
  return <Navigate to="/orgs" replace />;
}

export function ManagerOnly({ children }: { children: React.ReactNode }) {
  const { isManager, path } = useOrg();
  return isManager ? <>{children}</> : <Navigate to={path("my-jobs")} replace />;
}
