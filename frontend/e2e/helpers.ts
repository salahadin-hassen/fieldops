import { type APIRequestContext, type Page, expect, request } from "@playwright/test";

export const PASSWORD = "e2e-long-passphrase-42";
const run = Date.now().toString(36);
let seq = 0;
export const unique = (prefix: string) => `${prefix}-${run}-${++seq}`;

/** Create an account (and its own organization) through the public signup API. */
export async function signUp(baseURL: string, name: string, org: string) {
  const email = `${unique(name.toLowerCase().replace(/\W+/g, "."))}@e2e.fieldops.invalid`;
  // Send Origin like a browser does: over HTTPS, Django's CSRF check rejects a POST without
  // Origin or Referer, so without it these API calls pass on http://localhost but fail on a real host.
  const ctx = await request.newContext({ baseURL, extraHTTPHeaders: { Origin: new URL(baseURL).origin } });
  await ctx.get("/api/v1/auth/csrf/");
  const token = (await ctx.storageState()).cookies.find((c) => c.name === "csrftoken")!.value;
  const response = await ctx.post("/api/v1/auth/signup/", {
    data: { full_name: name, email, password: PASSWORD, organization_name: org },
    headers: { "X-CSRFToken": token },
  });
  expect(response.status(), await response.text()).toBe(201);
  const me = await response.json();
  return { email, ctx, token, slug: me.memberships[0].organization.slug as string };
}

/** Owner invites an existing account with a role, and that account accepts (all through the API). */
export async function addMember(
  owner: { ctx: APIRequestContext; slug: string },
  member: { ctx: APIRequestContext; email: string },
  role: string,
) {
  const csrf = async (ctx: APIRequestContext) => (await ctx.storageState()).cookies.find((c) => c.name === "csrftoken")!.value;
  const invited = await owner.ctx.post(`/api/v1/orgs/${owner.slug}/invitations/`, {
    data: { email: member.email, role },
    headers: { "X-CSRFToken": await csrf(owner.ctx) },
  });
  expect(invited.status(), await invited.text()).toBe(201);
  const token = ((await invited.json()).invite_url as string).split("/invite/")[1];
  const accepted = await member.ctx.post(`/api/v1/invitations/${token}/accept/`, { headers: { "X-CSRFToken": await csrf(member.ctx) } });
  expect(accepted.status(), await accepted.text()).toBe(200);
}

export async function login(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  // A real deployment limits sign-ins per address (10/min). The suite signs in more often than
  // that, so when the app says it is throttled, wait as long as it asks and try again.
  for (let attempt = 0; attempt < 4; attempt++) {
    await page.getByRole("button", { name: "Sign in" }).click();
    const throttled = page.getByRole("alert").filter({ hasText: /throttled/i });
    const outcome = await Promise.race([
      page.waitForURL((url) => !url.pathname.startsWith("/login")).then(() => "in" as const),
      throttled.waitFor().then(() => "throttled" as const),
    ]);
    if (outcome === "in") return;
    const seconds = Number((await throttled.textContent())?.match(/(\d+) second/)?.[1] ?? 10);
    await page.waitForTimeout((seconds + 1) * 1000);
  }
  await expect(page).not.toHaveURL(/\/login/);
}

export async function logout(page: Page) {
  await page.getByRole("button", { name: /Sign out/ }).first().click();
  await expect(page).toHaveURL(/\/login/);
}

/** A datetime-local value N hours from now, rounded to the hour. */
export function localInput(hoursFromNow: number) {
  const d = new Date(Date.now() + hoursFromNow * 3600_000);
  d.setMinutes(0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`;
}
