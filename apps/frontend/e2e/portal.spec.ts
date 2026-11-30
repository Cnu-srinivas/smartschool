import { expect, test } from "@playwright/test";

/** Parent portal flow against `next dev` + MSW (see playwright.config.ts). */
test("parent: switch child → view results → fees → pay online", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("parent");
  await page.getByLabel("Password").fill("parent123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/portal$/);
  await expect(page.getByText("Layla Haddad").first()).toBeVisible();

  // Switch to the second child.
  await page.getByRole("combobox", { name: "Select child" }).click();
  await page.getByRole("option", { name: /Karim Haddad/ }).click();
  await expect(page.getByText("Class 2 - B").first()).toBeVisible();

  // Results.
  await page.goto("/portal/exams");
  await expect(page.getByRole("heading", { name: "Examinations" })).toBeVisible();
  await expect(page.getByText("Viewing Karim Haddad")).toBeVisible();
  await page.getByRole("link", { name: "Mid-term" }).click();
  await expect(page).toHaveURL(/\/portal\/exams\/301$/);
  await expect(page.getByRole("cell", { name: "Mathematics" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Marksheet" })).toBeVisible();

  // Fees: select a due line and pay online (the mock provider returns straight to the app).
  await page.goto("/portal/fees");
  await expect(page.getByRole("heading", { name: "Fees" })).toBeVisible();
  await page.getByRole("checkbox", { name: /Tuition fee – Term 2/ }).click();
  await page.getByRole("button", { name: "Pay online" }).click();
  await page.getByRole("button", { name: "Continue to payment" }).click();
  await expect(page).toHaveURL(/\/portal\/fees\/payment-return\?ref=/);
  await expect(page.getByRole("heading", { name: "Payment received" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Download receipt" })).toBeVisible();
});

test("student: weekly timetable", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill("student123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/portal$/);
  await page.goto("/portal/timetable");
  await expect(page.getByRole("heading", { name: "Class Timetable" })).toBeVisible();
  await expect(page.getByText("Monday").first()).toBeVisible();
});
