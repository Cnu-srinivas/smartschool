import { expect, test } from "@playwright/test";

/** Runs against `next dev` with NEXT_PUBLIC_API_MOCKING=enabled (MSW), see playwright.config.ts. */
test("login → admin dashboard → settings pages", async ({ page }) => {
  await page.goto("/admin/settings/roles");
  // Middleware bounces anonymous users to /login?next=...
  await expect(page).toHaveURL(/\/login\?next=%2Fadmin%2Fsettings%2Froles/);

  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Password").fill("admin123");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/admin\/settings\/roles$/);
  await expect(page.getByRole("heading", { name: "Roles & Permissions" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Super Admin" })).toBeVisible();

  await page.getByRole("link", { name: "Dashboard" }).first().click();
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole("heading", { name: /Welcome, Super Admin/ })).toBeVisible();

  // Every menu item is implemented now: a phase-4 page renders its real heading.
  await page.goto("/admin/library/books");
  await expect(page.getByRole("heading", { name: "Books", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Coming soon" })).toHaveCount(0);
});

test("invalid credentials show an error", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Password").fill("nope");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("form", { name: "Sign in" }).getByRole("alert")).toContainText(
    "Invalid username or password.",
  );
});

test("parents land on the portal with a child switcher", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("parent");
  await page.getByLabel("Password").fill("parent123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/portal$/);
  await expect(page.getByText("Layla Haddad").first()).toBeVisible();
});
