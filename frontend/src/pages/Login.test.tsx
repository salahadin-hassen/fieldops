import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi } from "../test/utils";
import { LoginPage } from "./Login";

afterEach(() => vi.unstubAllGlobals());

function renderLogin() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

it("validates before calling the server", async () => {
  const { calls } = mockApi({ "GET auth/me/": { status: 401, body: { error: { code: "not_authenticated", message: "", fields: {} } } } });
  renderLogin();
  await userEvent.type(screen.getByLabelText("Email"), "not-an-email");
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
  expect(screen.getByText("Enter your password.")).toBeInTheDocument();
  expect(screen.getByLabelText("Email")).toHaveAttribute("aria-invalid", "true");
  expect(calls.filter((c) => c.path === "auth/login/")).toHaveLength(0);
});

it("shows the server's message for bad credentials", async () => {
  mockApi({
    "GET auth/me/": { status: 401, body: { error: { code: "not_authenticated", message: "", fields: {} } } },
    "POST auth/login/": { status: 400, body: { error: { code: "invalid_credentials", message: "Invalid email or password.", fields: {} } } },
  });
  renderLogin();
  await userEvent.type(screen.getByLabelText("Email"), "a@b.test");
  await userEvent.type(screen.getByLabelText("Password"), "wrong-password");
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
});
