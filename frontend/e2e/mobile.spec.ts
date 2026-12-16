import { expect, test } from "@playwright/test";
import { addMember, login, signUp } from "./helpers";

test("technician workspace fits a phone screen", async ({ page, baseURL }) => {
  const owner = await signUp(baseURL!, "Mobile Owner", "Mobile Co");
  const tech = await signUp(baseURL!, "Mobile Tech", "Mobile Tech Own");
  await addMember(owner, tech.email, "technician");
  await login(page, tech.email);
  await page.getByRole("link", { name: /Mobile Co/ }).click();
  await expect(page.getByText("No jobs assigned to you")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
