import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { membership, mockApi } from "../test/utils";
import { InvitePage } from "./Invite";

afterEach(() => vi.unstubAllGlobals());

const preview = {
  organization_name: "Acme Cooling", email: "sam@person.test", role: "technician", invited_by_name: "Olivia Owner",
  expires_at: "2030-01-08T00:00:00Z", has_account: false,
};
const me = (email: string) => ({ user: { id: 1, email, full_name: "Sam" }, memberships: [] });

function renderInvite() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/invite/tok123"]}>
        <Routes>
          <Route path="/invite/:token" element={<InvitePage />} />
          <Route path="*" element={<p>navigated away</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("invitation page", () => {
  it("lets a new person create an account; the email comes from the invitation", async () => {
    const { calls } = mockApi({
      "GET invitations/tok123/": { body: preview },
      "GET auth/me/": { status: 401, body: { error: { code: "not_authenticated", message: "", fields: {} } } },
      "POST auth/signup/": { status: 201, body: { ...me("sam@person.test"), memberships: [membership("technician")] } },
    });
    renderInvite();
    expect(await screen.findByText(/invited/)).toHaveTextContent("Olivia Owner invited sam@person.test to join Acme Cooling as a technician.");
    expect(screen.getByLabelText("Email")).toHaveValue("sam@person.test");
    await userEvent.type(screen.getByLabelText("Your name"), "Sam Tech");
    await userEvent.type(screen.getByLabelText("Password"), "a-long-passphrase");
    await userEvent.click(screen.getByRole("button", { name: "Create account and join" }));
    expect(await screen.findByText("navigated away")).toBeInTheDocument();
    const body = calls.find((c) => c.path === "auth/signup/")?.body as Record<string, string>;
    expect(body).toEqual({ full_name: "Sam Tech", password: "a-long-passphrase", invitation_token: "tok123" });
  });

  it("asks an existing account holder to sign in, then come back", async () => {
    mockApi({
      "GET invitations/tok123/": { body: { ...preview, has_account: true } },
      "GET auth/me/": { status: 401, body: { error: { code: "not_authenticated", message: "", fields: {} } } },
    });
    renderInvite();
    const link = await screen.findByRole("link", { name: "Sign in to accept" });
    expect(link).toHaveAttribute("href", "/login?next=%2Finvite%2Ftok123&email=sam%40person.test");
  });

  it("accepts for the signed-in invitee and refuses a different account", async () => {
    const { calls } = mockApi({
      "GET invitations/tok123/": { body: preview },
      "GET auth/me/": { body: me("Sam@Person.test") },
      "POST invitations/tok123/accept/": { body: membership("technician") },
    });
    const view = renderInvite();
    await userEvent.click(await screen.findByRole("button", { name: "Accept invitation" }));
    expect(await screen.findByText("navigated away")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "invitations/tok123/accept/")).toBe(true);
    view.unmount();

    mockApi({ "GET invitations/tok123/": { body: preview }, "GET auth/me/": { body: me("other@person.test") } });
    renderInvite();
    expect(await screen.findByRole("heading", { name: "Wrong account" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Accept invitation" })).not.toBeInTheDocument();
  });

  it("explains an invalid or used link", async () => {
    mockApi({
      "GET invitations/tok123/": { status: 404, body: { error: { code: "not_found", message: "This invitation link is not valid.", fields: {} } } },
      "GET auth/me/": { status: 401, body: { error: { code: "not_authenticated", message: "", fields: {} } } },
    });
    renderInvite();
    expect(await screen.findByRole("heading", { name: "Invitation not valid" })).toBeInTheDocument();
    expect(screen.getByText("This invitation link is not valid.")).toBeInTheDocument();
  });
});
