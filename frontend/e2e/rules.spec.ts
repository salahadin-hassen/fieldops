import { expect, test } from "@playwright/test";
import { addMember, login, signUp } from "./helpers";

test("a technician cannot reach another organization's data", async ({ page, baseURL }) => {
  const acme = await signUp(baseURL!, "Acme Owner", "Acme Isolation");
  const rival = await signUp(baseURL!, "Rival Owner", "Rival Isolation");
  const tech = await signUp(baseURL!, "Tech Person", "Tech's own");
  await addMember(acme, tech, "technician");

  await login(page, tech.email);
  // The UI refuses the foreign org…
  await page.goto(`/o/${rival.slug}/work-orders`);
  await expect(page.getByText("You are not a member of this organization.")).toBeVisible();
  // …and so does the API, which is what actually matters.
  for (const path of ["work-orders/", "customers/", "overview/"]) {
    const response = await page.request.get(`/api/v1/orgs/${rival.slug}/${path}`);
    expect(response.status()).toBe(404);
  }
  // Inside their own org a technician cannot read business-wide records either.
  expect((await page.request.get(`/api/v1/orgs/${acme.slug}/customers/`)).status()).toBe(403);
  await page.goto(`/o/${acme.slug}/customers`);
  await expect(page).toHaveURL(new RegExp(`/o/${acme.slug}/my-jobs`));
});

test("an invalid status transition is rejected by the server", async ({ page, baseURL }) => {
  const owner = await signUp(baseURL!, "Rule Owner", "Rules Co");
  await login(page, owner.email);
  const csrf = (await page.context().cookies()).find((c) => c.name === "csrftoken")!.value;
  // Origin as a browser would send it: Django requires it (or Referer) for HTTPS POSTs.
  const headers = { "X-CSRFToken": csrf, Origin: new URL(baseURL!).origin };
  const api = (p: string) => `/api/v1/orgs/${owner.slug}/${p}`;
  const customer = await (await page.request.post(api("customers/"), {
    headers, data: { name: "Bob", initial_location: { label: "Shop", address_line1: "1 Rd", city: "Town" } },
  })).json();
  const sr = await (await page.request.post(api("service-requests/"), {
    headers, data: { customer: customer.id, location: customer.locations[0].id, title: "Leak", description: "Drip" },
  })).json();
  const est = await (await page.request.post(api("estimates/"), { headers, data: { service_request: sr.id } })).json();
  await page.request.post(api(`estimates/${est.id}/lines/`), { headers, data: { kind: "labor", description: "Fix", quantity: "1", unit_price: "50" } });
  await page.request.post(api(`estimates/${est.id}/submit/`), { headers });
  await page.request.post(api(`estimates/${est.id}/approve/`), { headers, data: { decided_by_name: "Bob", method: "phone" } });
  const wo = await (await page.request.post(api(`estimates/${est.id}/convert/`), { headers })).json();

  // Completing a draft work order is not a valid transition.
  const response = await page.request.post(api(`work-orders/${wo.id}/approve/`), { headers });
  expect(response.status()).toBe(409);
  expect((await response.json()).error.code).toBe("invalid_transition");
  // Converting twice does not create a second work order.
  const again = await page.request.post(api(`estimates/${est.id}/convert/`), { headers });
  expect(again.status()).toBe(409);
  expect((await again.json()).error.existing_id).toBe(wo.id);

  // The UI never offers the invalid action in the first place.
  await page.goto(`/o/${owner.slug}/work-orders/${wo.id}`);
  await expect(page.getByRole("heading", { name: "Dispatch" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve work" })).toHaveCount(0);
});

test("time off shows on the schedule board and blocks assignment", async ({ page, baseURL }) => {
  const owner = await signUp(baseURL!, "Board Owner", "Board Co");
  const tech = await signUp(baseURL!, "Sam Tech", "Sam's own");
  await addMember(owner, tech, "technician");
  await login(page, owner.email);

  await page.getByRole("link", { name: "Schedule", exact: true }).click();
  await expect(page.getByRole("rowheader", { name: /Sam Tech/ })).toContainText("Free");
  await page.getByRole("button", { name: "Add time off" }).click();
  const dialog = page.getByRole("dialog", { name: "Add time off" });
  await dialog.getByLabel("Technician").selectOption({ label: "Sam Tech" });
  await dialog.getByLabel("Reason").fill("Refrigerant certification");
  await dialog.getByRole("button", { name: "Add time off" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("rowheader", { name: /Sam Tech/ })).toContainText("Off");
  await expect(page.getByText("Sam Tech, Refrigerant certification")).toBeVisible();

  // The server refuses to book the technician during that time.
  const csrf = (await page.context().cookies()).find((c) => c.name === "csrftoken")!.value;
  // Origin as a browser would send it: Django requires it (or Referer) for HTTPS POSTs.
  const headers = { "X-CSRFToken": csrf, Origin: new URL(baseURL!).origin };
  const api = (p: string) => `/api/v1/orgs/${owner.slug}/${p}`;
  const members = await (await page.request.get(api("members/?role=technician"))).json();
  const customer = await (await page.request.post(api("customers/"), {
    headers, data: { name: "Kim", initial_location: { label: "Home", address_line1: "2 Rd", city: "Town" } },
  })).json();
  const sr = await (await page.request.post(api("service-requests/"), {
    headers, data: { customer: customer.id, location: customer.locations[0].id, title: "No heat", description: "Cold" },
  })).json();
  const est = await (await page.request.post(api("estimates/"), { headers, data: { service_request: sr.id } })).json();
  await page.request.post(api(`estimates/${est.id}/lines/`), { headers, data: { kind: "labor", description: "Fix", quantity: "1", unit_price: "50" } });
  await page.request.post(api(`estimates/${est.id}/submit/`), { headers });
  await page.request.post(api(`estimates/${est.id}/approve/`), { headers, data: { decided_by_name: "Kim", method: "phone" } });
  const wo = await (await page.request.post(api(`estimates/${est.id}/convert/`), { headers })).json();
  const start = new Date();
  start.setHours(10, 0, 0, 0);
  await page.request.post(api(`work-orders/${wo.id}/schedule/`), {
    headers, data: { scheduled_start: start.toISOString(), scheduled_end: new Date(start.getTime() + 3600_000).toISOString() },
  });
  const assign = await page.request.post(api(`work-orders/${wo.id}/assign/`), { headers, data: { technician: members.results[0].id } });
  expect(assign.status()).toBe(409);
  expect((await assign.json()).error.code).toBe("technician_unavailable");
});
