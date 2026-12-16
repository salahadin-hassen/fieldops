import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import type { MyMembership, Role } from "../api/types";
import { OrgProvider } from "../features/session";

export function membership(role: Role): MyMembership {
  return {
    id: "m-1",
    role,
    organization: { id: "o-1", name: "Acme Cooling", slug: "acme", timezone: "UTC", default_tax_rate: "0.00", payment_terms_days: 14 },
  };
}

/** Route fetch calls by "METHOD path" to canned JSON responses. Unmatched calls fail the test. */
export function mockApi(routes: Record<string, { status?: number; body?: unknown }>) {
  const calls: { method: string; path: string; body: unknown; headers: Record<string, string> }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const method = init?.method ?? "GET";
    const path = url.pathname.replace("/api/v1/", "") + url.search;
    calls.push({
      method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined,
      headers: (init?.headers ?? {}) as Record<string, string>,
    });
    const match = routes[`${method} ${path}`] ?? routes[`${method} ${url.pathname.replace("/api/v1/", "")}`];
    if (!match) throw new Error(`Unmocked request: ${method} ${path}`);
    const status = match.status ?? 200;
    return new Response(status === 204 ? null : JSON.stringify(match.body ?? {}), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  document.cookie = "csrftoken=test-token";
  return { fetchMock, calls };
}

export function renderInOrg(ui: ReactNode, { role = "manager", path = "/o/acme", pattern = "/o/:slug" }: { role?: Role; path?: string; pattern?: string } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <OrgProvider membership={membership(role)}>
          <Routes>
            <Route path={pattern} element={ui} />
            <Route path="*" element={<p>navigated away</p>} />
          </Routes>
        </OrgProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
