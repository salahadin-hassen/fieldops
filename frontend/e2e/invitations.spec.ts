import { expect, test } from "@playwright/test";
import { PASSWORD, login, signUp, unique } from "./helpers";

test("an owner invites a new technician, who joins from the link", async ({ page, browser, baseURL }) => {
  const owner = await signUp(baseURL!, "Inviting Owner", "Invite Co");
  await login(page, owner.email);
  await page.getByRole("link", { name: "Team" }).click();
  const email = `${unique("new.tech")}@e2e.fieldops.invalid`;
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Send invitation" }).click();
  const link = await page.getByLabel("Invitation link").inputValue();
  await expect(page.getByRole("table", { name: "Invitations" })).toContainText(email);

  // The invitee has no account and opens the link in their own browser.
  const invitee = await browser.newContext();
  const tab = await invitee.newPage();
  await tab.goto(new URL(link).pathname);
  await expect(tab.getByText(/invited/)).toContainText("to join Invite Co as a technician");
  await expect(tab.getByLabel("Email")).toHaveValue(email);
  await tab.getByLabel("Your name").fill("Nia Newhire");
  await tab.getByLabel("Password").fill(PASSWORD);
  await tab.getByRole("button", { name: "Create account and join" }).click();
  await expect(tab.getByRole("heading", { name: "My jobs" })).toBeVisible();

  // The link is single use.
  await tab.goto(new URL(link).pathname);
  await expect(tab.getByRole("heading", { name: "Invitation not valid" })).toBeVisible();
  await invitee.close();

  // The owner now sees them on the team, and the invitation is gone from the pending list.
  await page.reload();
  await expect(page.getByRole("table", { name: "Members" })).toContainText("Nia Newhire");
  await expect(page.getByRole("table", { name: "Invitations" })).toHaveCount(0);
});
