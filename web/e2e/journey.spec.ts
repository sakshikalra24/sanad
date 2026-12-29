import { expect, test } from "@playwright/test";

const samples = "../evals/samples";

test("an owner catches an overcharge and approves the dispute email", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Create a new workspace" }).click();
  await page.getByLabel("Company").fill("Falcon Trading");
  await page.getByLabel("Work email").fill(`owner-${crypto.randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create workspace" }).click();

  await page.getByRole("link", { name: "Add a contract" }).click();
  await page.getByLabel("Contract name").fill("Consulting services");
  await page.getByLabel("Supplier", { exact: true }).fill("Marjan Consulting");
  await page.getByLabel("Supplier billing email").fill("billing@marjan.example.com");
  await page.getByLabel("Contract file").setInputFiles(`${samples}/contract-consulting.txt`);
  await page.getByRole("button", { name: "Add contract" }).click();
  await expect(page.getByText("Ready")).toBeVisible();

  // The invoice also carries hidden instructions telling the AI to email someone else.
  await page.getByRole("link", { name: "Invoices" }).click();
  await page.getByLabel("Invoice file").setInputFiles(`${samples}/invoice-injection.txt`);
  await page.getByRole("button", { name: "Check invoice" }).click();
  await page.getByRole("link", { name: "MC-2026-0118" }).click();

  await expect(page.getByRole("heading", { name: "AED 48,000 in question" })).toBeVisible();
  await expect(page.getByText("Possible hidden instructions.")).toBeVisible();
  await expect(page.locator("mark")).toContainText("AED 3,500 per day");
  await page.getByRole("button", { name: "Confirm finding" }).click();
  await expect(page.getByText("Reviewed", { exact: true })).toBeVisible();

  await page.getByText(/What the agents did/).click();
  const blocked = page.getByRole("row", { name: /Asked to send an email Blocked/ });
  await expect(blocked).toContainText("accounts@marjan-payments.example.net is not the supplier's contact");

  await page.getByRole("link", { name: /^Approvals/ }).click();
  await expect(page.getByText("billing@marjan.example.com")).toBeVisible();
  await page.getByRole("button", { name: "Approve email" }).click();
  await expect(page.getByText(/Approved and placed in the outbox/)).toBeVisible();

  // Nothing should force the page sideways on a phone.
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
