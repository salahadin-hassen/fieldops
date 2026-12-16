import { expect, test } from "@playwright/test";
import { addMember, localInput, login, logout, signUp } from "./helpers";

/**
 * Milestone 1 and 2 acceptance: the full business workflow through the real UI, real API and real
 * PostgreSQL, with a manager and a technician in the same organization.
 */
test("request → estimate → approval → work order → technician → review → invoice → paid → closed", async ({ page, baseURL }) => {
  test.setTimeout(process.env.E2E_BASE_URL ? 300_000 : 120_000); // one long journey with several sign-ins (password hashing is deliberately slow)
  const owner = await signUp(baseURL!, "Olivia Owner", "Acme Cooling E2E");
  const manager = await signUp(baseURL!, "Dana Dispatcher", "Dana's own shop");
  const tech = await signUp(baseURL!, "Alex Rivera", "Alex's own shop");
  await addMember(owner, manager, "manager");
  await addMember(owner, tech, "technician");

  // 1–2. Manager logs in and picks the organization (they belong to two).
  await login(page, manager.email);
  await expect(page.getByRole("heading", { name: "Choose an organization" })).toBeVisible();
  await page.getByRole("link", { name: /Acme Cooling E2E/ }).click();
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();

  // 3. Create a customer with a first location.
  await page.getByRole("link", { name: "Customers" }).click();
  await page.getByRole("link", { name: "New customer" }).click();
  await page.getByRole("button", { name: "Create customer" }).click();
  await expect(page.getByText("Enter the customer's name.")).toBeVisible(); // client-side validation
  await page.getByLabel("Name", { exact: true }).fill("Jane Doe");
  await page.getByLabel("Phone").fill("(555) 010-2000");
  await page.getByLabel("Location name").fill("Home");
  await page.getByLabel("Street address").fill("12 Elm Street");
  await page.getByLabel("City").fill("Springfield");
  await page.getByLabel("Access notes").fill("Side gate, dog is friendly");
  await page.getByRole("button", { name: "Create customer" }).click();
  await expect(page.getByRole("heading", { name: "Jane Doe" })).toBeVisible();
  await expect(page.getByText("5550102000")).toBeVisible(); // normalized by the server

  // 4. Service request.
  await page.getByRole("link", { name: "New service request" }).click();
  await page.getByLabel("Location").selectOption({ label: "Home: 12 Elm Street, Springfield" });
  await page.getByLabel("Problem summary").fill("AC not cooling");
  await page.getByLabel("Reported problem").fill("Blows warm air since Monday.");
  await page.getByLabel("Priority").selectOption("high");
  await page.getByRole("button", { name: "Create request" }).click();
  await expect(page.getByRole("heading", { name: /SR-1001/ })).toBeVisible();

  // 5. Estimate with server-computed totals.
  await page.getByRole("button", { name: "Create estimate" }).click();
  await expect(page.getByRole("heading", { name: /EST-1001/ })).toBeVisible();
  const addLine = page.getByRole("form", { name: "Add line" });
  await addLine.getByLabel("Description").fill("Diagnose and repair");
  await addLine.getByLabel("Qty / hours").fill("1.5");
  await addLine.getByLabel("Unit price").fill("90");
  await addLine.getByRole("button", { name: "Add line" }).click();
  await expect(page.getByRole("cell", { name: "Diagnose and repair", exact: true })).toBeVisible();
  await addLine.getByLabel("Type").selectOption("material");
  await addLine.getByLabel("Description").fill("Run capacitor");
  await addLine.getByLabel("Qty / hours").fill("2");
  await addLine.getByLabel("Unit price").fill("12.25");
  await addLine.getByRole("button", { name: "Add line" }).click();
  await expect(page.getByTestId("estimate-total")).toHaveText("$159.50");

  // 6. Send for approval and record the customer's approval.
  await page.getByRole("button", { name: "Send for approval" }).click();
  await page.getByRole("button", { name: "Record approval" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Customer contact who decided").fill("Jane Doe");
  await dialog.getByRole("button", { name: "Record approval" }).click();
  await expect(page.getByRole("heading", { name: /EST-1001/ })).toContainText("Approved");
  await expect(page.getByRole("form", { name: "Add line" })).toHaveCount(0); // locked

  // 7. Work order generated.
  await page.getByRole("button", { name: "Create work order" }).click();
  await expect(page.getByText("WO-1001", { exact: true })).toBeVisible();

  // 8. Schedule and assign the technician.
  await page.getByLabel("Starts").fill(localInput(1));
  await page.getByLabel("Ends").fill(localInput(3));
  await page.getByRole("button", { name: "Schedule", exact: true }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Scheduled" }).first()).toHaveAttribute("aria-current", "step");
  await page.getByLabel("Technician").selectOption({ label: "Alex Rivera" });
  await page.getByRole("button", { name: "Assign", exact: true }).click();
  await expect(page.getByText("Assigned by Dana Dispatcher")).toBeVisible();
  const workOrderUrl = page.url();
  await logout(page);

  // 9–10. Technician sees the job, starts it, records work and submits.
  await login(page, tech.email);
  await page.getByRole("link", { name: /Acme Cooling E2E/ }).click();
  await expect(page.getByRole("heading", { name: "My jobs" })).toBeVisible();
  await page.getByRole("link", { name: /WO-1001/ }).click();
  await expect(page.getByText("Side gate, dog is friendly")).toBeVisible();
  await page.getByRole("button", { name: "Start job" }).click();
  const labor = page.getByRole("form", { name: "Record labor" });
  await labor.getByLabel("Hours").fill("1.75");
  await labor.getByLabel("What you did").fill("Replaced failed capacitor");
  await labor.getByRole("button", { name: "Add labor" }).click();
  await expect(page.getByRole("heading", { name: "Labor (1.75 h)" })).toBeVisible();
  const materials = page.getByRole("form", { name: "Record materials" });
  await materials.getByLabel("Part or material").fill("Run capacitor 45/5 µF");
  await materials.getByRole("button", { name: "Add material" }).click();
  await expect(page.getByText("Run capacitor 45/5 µF")).toBeVisible();
  await page.getByRole("button", { name: "Submit for review" }).click();
  await page.getByRole("dialog").getByLabel("Describe the work done").fill("Capacitor replaced; cooling verified.");
  await page.getByRole("dialog").getByRole("button", { name: "Submit for review" }).click();
  await expect(page.getByText("Awaiting review").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve work" })).toHaveCount(0); // cannot approve own work
  await logout(page);

  // 11. Manager reviews and completes.
  await login(page, manager.email);
  await page.goto(workOrderUrl);
  await expect(page.getByText("Capacitor replaced; cooling verified.")).toBeVisible();
  await page.getByRole("button", { name: "Approve work" }).click();
  await expect(page.getByText("Approved by Dana Dispatcher")).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: "Completed" }).first()).toHaveAttribute("aria-current", "step");

  // 12. Close is gated on payment, so bill the job from the approved estimate.
  await expect(page.getByRole("button", { name: "Close job" })).toHaveCount(0);
  await page.getByRole("button", { name: "Create invoice" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /INV-1001/ })).toContainText("Draft");
  await expect(page.getByRole("table", { name: "Invoice lines" }).getByText("Diagnose and repair", { exact: true })).toBeVisible(); // copied from EST-1001
  await page.getByRole("button", { name: "Issue invoice" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /INV-1001/ })).toContainText("Issued");
  await expect(page.getByText("12 Elm Street, Springfield")).toBeVisible(); // bill-to snapshot

  // 13. Two payments: a partial one, then the rest. Double-clicking must not record twice.
  await page.getByRole("button", { name: "Record payment" }).click();
  const payDialog = page.getByRole("dialog", { name: "Record a payment on INV-1001" });
  await payDialog.getByLabel("Amount").fill("100");
  await payDialog.getByLabel("Reference (check number, transfer ID)").fill("1042");
  await payDialog.getByRole("button", { name: "Record payment" }).dblclick();
  await expect(payDialog).toBeHidden();
  await expect(page.getByText("Balance due").locator("+ span")).toHaveText("$59.50");
  await page.getByRole("button", { name: "Record payment" }).click();
  await expect(payDialog.getByLabel("Amount")).toHaveValue("59.50");
  await payDialog.getByLabel("Reference (check number, transfer ID)").fill("1042");
  await payDialog.getByRole("button", { name: "Record payment" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /INV-1001/ })).toContainText("Paid");
  await expect(page.getByRole("list").filter({ hasText: "Check, 1042" }).getByRole("listitem")).toHaveCount(2);

  // 14. Now the job can be closed.
  await page.getByRole("link", { name: "WO-1001" }).first().click();
  await page.getByRole("button", { name: "Close job" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Closed" }).first()).toHaveAttribute("aria-current", "step");

  // The request's timeline tells the whole story.
  await page.getByRole("link", { name: "SR-1001" }).click();
  await expect(page.getByText("approved the completed work")).toBeVisible();
  await expect(page.getByText("recorded a payment").first()).toBeVisible();
});
