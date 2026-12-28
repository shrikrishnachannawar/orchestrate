import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("**/*", async route => {
    const url = new URL(route.request().url());
    if (url.hostname !== "127.0.0.1") await route.abort();
    else await route.continue();
  });
});

test("dashboard displays offline model comparison and refreshes a sample benchmark", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Model optimization" })).toBeVisible();
  await expect(page.getByText("Sample results", {exact: true})).toBeVisible();
  await page.screenshot({path: "test-results/dashboard.png"});
  await page.getByRole("button", { name: "New benchmark" }).click();
  await expect(page.getByRole("heading", { name: "Configure a benchmark" })).toBeVisible();
  await page.getByLabel("Benchmark name").fill("Research test");
  await page.getByRole("button", { name: "Add case" }).click();
  await expect(page.getByLabel("Case name")).toHaveCount(4);
  await page.getByRole("button", { name: "Remove case" }).last().click();
  await page.getByRole("button", { name: "Preview benchmark" }).click();
  await expect(page.getByRole("heading", { name: "Model optimization" })).toBeVisible();
  await expect(page.getByText("Research test", { exact: true })).toHaveCount(2);
  await expect(page.getByText("Sample comparison refreshed using your entered estimates.")).toBeVisible();
});

test("demo execution pauses and resolves approval without provider requests", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Workflow runner", exact: true }).click();
  await page.getByLabel("Require human approval before model execution").check();
  await page.getByRole("button", { name: "Simulate run" }).click();
  await expect(page.getByText("Approval required", {exact: true})).toBeVisible();
  await page.getByRole("button", { name: "Reject", exact: true }).click();
  await expect(page.getByText("cancelled", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Simulate run" }).click();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByText(/Sample approved output from/)).toBeVisible();
  await page.getByLabel("Require human approval before model execution").uncheck();
  await page.getByRole("button", { name: "Simulate run" }).click();
  await expect(page.getByText("succeeded", { exact: true })).toBeVisible();
  await expect(page.getByText(/Sample output from/)).toBeVisible();
  await page.getByRole("button", { name: "Credentials", exact: true }).click();
  await expect(page.getByRole("button", { name: "Secure credential" })).toBeDisabled();
});
