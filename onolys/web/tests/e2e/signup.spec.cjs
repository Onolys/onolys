const { test, expect } = require("@playwright/test");
const { collect, field, emailFor, signUp, spa, navLinks, PW } = require("./helpers.cjs");

const { verifyEmail } = require("./helpers.cjs");

const create = (page) => page.getByRole("button", { name: "Create account" });

test.describe("signup", () => {






  test("double click creates one account and lands on /verify-email", async ({ page }) => {
    const c = collect(page);
    await page.goto("/signup");
    await field(page, "Email").fill(emailFor(page, "dbl@example.com"));
    await field(page, "Password").fill(PW);
    await field(page, "Confirm password").fill(PW);
    await create(page).dblclick();
    await expect(page).toHaveURL(/verify-email/);
    expect(c.pageerrors).toEqual([]);
  });

  test("the Enter key creates one account and lands on /verify-email", async ({ page }) => {
    await page.goto("/signup");
    await field(page, "Email").fill(emailFor(page, "enter@example.com"));
    await field(page, "Password").fill(PW);
    await field(page, "Confirm password").fill(PW);
    await field(page, "Password").press("Enter");
    await expect(page).toHaveURL(/verify-email/);
  });

  test("verify-email page hints at the spam folder, nudges once, then verification lands on the dashboard", async ({ page }) => {
    const email = "spam-hint@example.com";
    let verificationRequests = 0;
    page.on("request", (r) => { if (r.url().endsWith("/v1/auth/email/verification") && r.method() === "POST") verificationRequests++; });
    await signUp(page, email);
    await expect(page).toHaveURL(/\/verify-email/);
    await expect(page.getByText(/spam folder/i)).toBeVisible();
    await page.getByRole("button", { name: "I've verified", exact: true }).click();
    await expect(page.getByRole("status")).toContainText("haven't seen your verification");
    expect(verificationRequests).toBe(1);
    await verifyEmail(page, email);
    await expect(page.getByRole("heading", { name: /^Welcome/ })).toBeVisible();
  });

  test("Use a different email returns to /signup", async ({ page }) => {
    await signUp(page, "diff@example.com");
    await page.getByRole("button", { name: "Use a different email" }).click();
    await expect(page).toHaveURL(/\/signup/);
  });

  test.describe("unverified state", () => {

    test("protected routes redirect to /verify-email (next preserved); login/signup redirect there too", async ({ page }) => {
      await signUp(page, "unv2@example.com");
      await expect(page).toHaveURL(/verify-email/); // account created and signed in before navigating on
      await spa(page, "/sessions/new");
      await expect(page).toHaveURL(/verify-email\?next=%2Fsessions%2Fnew/);
      await spa(page, "/settings");
      await expect(page).toHaveURL(/verify-email\?next=%2Fsettings/);
      await spa(page, "/login");
      await expect(page).toHaveURL(/verify-email/);
    });

    test("unverified header offers only account-safe links", async ({ page }) => {
      await signUp(page, "unv3@example.com");
      const links = await navLinks(page);
      for (const t of ["Sessions", "New Session", "New session", "Settings"]) expect(links).not.toContain(t);
    });

    test("verifying lands on the dashboard (next restored)", async ({ page }) => {
      await signUp(page, "unv4@example.com");
      await expect(page).toHaveURL(/verify-email/); // account created and signed in before navigating on
      await spa(page, "/sessions/new");
      await expect(page).toHaveURL(/verify-email\?next=%2Fsessions%2Fnew/);
      // Consume the issued email action in another tab; the original keeps its own next.
      const actionPage = await page.context().newPage();
      await verifyEmail(page, "unv4@example.com", { actionPage, continueToApp: false });
      await actionPage.close();
      await page.bringToFront();
      await expect(page).toHaveURL(/\/sessions\/new$/);
      await expect(page.getByRole("heading", { name: "New session" })).toBeVisible();
    });
  });
});
