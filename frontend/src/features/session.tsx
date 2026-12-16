import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, type ReactNode } from "react";
import { ApiError, get, post } from "../api/client";
import type { Me, MyMembership, Role } from "../api/types";

export const meKey = ["me"] as const;

/** The signed-in user, or null when signed out (401 is an answer here, not an error). */
export function useMe() {
  return useQuery({
    queryKey: meKey,
    queryFn: async () => {
      try {
        return await get<Me>("auth/me/");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: 60_000,
  });
}

export function useLogin() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; password: string }) => post<Me>("auth/login/", body),
    onSuccess: (me) => {
      client.clear();
      client.setQueryData(meKey, me);
    },
  });
}

export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => post<void>("auth/logout/"),
    onSettled: () => {
      client.clear();
      client.setQueryData(meKey, null);
    },
  });
}

export interface OrgContextValue {
  slug: string;
  membership: MyMembership;
  role: Role;
  isManager: boolean;
  isOwner: boolean;
  /** Path inside this org, e.g. path("customers") → /o/acme/customers */
  path: (sub?: string) => string;
  /** API path inside this org, e.g. api("customers/") → orgs/acme/customers/ */
  api: (sub?: string) => string;
}

const OrgContext = createContext<OrgContextValue | null>(null);

export function OrgProvider({ membership, children }: { membership: MyMembership; children: ReactNode }) {
  const slug = membership.organization.slug;
  const value: OrgContextValue = {
    slug,
    membership,
    role: membership.role,
    isManager: membership.role === "owner" || membership.role === "manager",
    isOwner: membership.role === "owner",
    path: (sub = "") => `/o/${slug}${sub ? `/${sub}` : ""}`,
    api: (sub = "") => `orgs/${slug}/${sub}`,
  };
  return <OrgContext.Provider value={value}>{children}</OrgContext.Provider>;
}

export function useOrg() {
  const value = useContext(OrgContext);
  if (!value) throw new Error("useOrg must be used inside an organization route");
  return value;
}
