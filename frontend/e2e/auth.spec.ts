import { test, expect, Page } from "@playwright/test";
import * as path from "path";

const SCREENSHOT_DIR = path.resolve(__dirname, "../../docs/screenshots/step2");

/**
 * Utility to toggle theme and capture 1440x900 screenshots in both light and dark modes.
 */
async function captureThemedScreenshots(page: Page, baseFilename: string) {
  // Light mode
  await page.evaluate(() => {
    localStorage.setItem("microinsight_theme", "light");
    document.documentElement.classList.remove("dark");
  });
  await page.waitForTimeout(300);
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, `${baseFilename}-light.png`),
    fullPage: false,
  });

  // Dark mode
  await page.evaluate(() => {
    localStorage.setItem("microinsight_theme", "dark");
    document.documentElement.classList.add("dark");
  });
  await page.waitForTimeout(300);
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, `${baseFilename}-dark.png`),
    fullPage: false,
  });
}

function getAlert(page: Page) {
  return page.locator("[role='alert']:not(#__next-route-announcer__)");
}

test.describe("MicroInsight Authentication & Security E2E", () => {
  test.beforeEach(async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
  });

  test("1. Sign up -> Verify via mock outbox -> Log in -> Reach app shell -> Log out", async ({
    page,
    request,
  }) => {
    const timestamp = Date.now();
    const ownerEmail = `owner.${timestamp}@example.com`;
    const ownerPassword = "SecureP@ssw0rd2026!";

    // Navigate to /signup
    await page.goto("/signup");
    await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();

    // Capture screenshots of /signup
    await captureThemedScreenshots(page, "01-signup");

    // Fill signup form
    await page.fill("#org-name", "Acme Platform");
    await page.fill("#full-name", "Alice Owner");
    await page.fill("#work-email", ownerEmail);
    await page.fill("#signup-password", ownerPassword);

    // Verify all password rules are satisfied client-side
    await expect(page.getByText("At least 8 characters")).toBeVisible();
    await expect(page.getByText("One uppercase letter (A-Z)")).toBeVisible();

    // Submit registration
    await page.getByRole("button", { name: "Create workspace" }).click();

    // Verify confirmation screen (anti-enumeration)
    await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
    await expect(
      page.getByText("We have sent a verification email to your address.")
    ).toBeVisible();

    // Retrieve verification token from mock email outbox
    const outboxRes = await request.get("/api/v1/auth/test-outbox");
    expect(outboxRes.ok()).toBeTruthy();
    const outbox = await outboxRes.json();
    const emailMsg = outbox
      .reverse()
      .find((m: any) => m.to_email === ownerEmail.toLowerCase());
    expect(emailMsg).toBeDefined();
    expect(emailMsg.token).toBeTruthy();

    const verificationToken = emailMsg.token;

    // Navigate to /verify-email with the token
    await page.goto(`/verify-email?token=${verificationToken}`);

    // Verify auto-verification and confirmation message
    await expect(
      page.getByText("Your email address has been verified successfully.")
    ).toBeVisible({ timeout: 10000 });

    // Click Continue to Login link
    await page.getByRole("link", { name: "Continue to Login" }).click();

    // Wait for redirect to /login
    await page.waitForURL("**/login", { timeout: 10000 });
    await expect(page.getByRole("heading", { name: "Sign in to MicroInsight" })).toBeVisible();

    // Capture screenshots of /login
    await captureThemedScreenshots(page, "02-login");

    // Log in with credentials
    await page.fill("#login-email", ownerEmail);
    await page.fill("#login-password", ownerPassword);
    await page.getByRole("button", { name: "Sign in" }).click();

    // Reach App Shell (Dashboard)
    await page.waitForURL("**/", { timeout: 10000 });
    await expect(page.getByText("System Degraded")).toBeVisible();
    await expect(page.getByRole("banner").getByText("Overview")).toBeVisible();

    // Capture screenshots of authenticated App Shell
    await captureThemedScreenshots(page, "03-app-shell-overview");

    // Log out: Open user profile menu in TopBar and click Sign out
    const userMenuButton = page.getByRole("button", { name: "User account menu" });
    await userMenuButton.click();
    await expect(page.getByRole("menuitem", { name: "Sign out" })).toBeVisible();
    await page.getByRole("menuitem", { name: "Sign out" }).click();

    // Assert redirected back to /login
    await page.waitForURL("**/login", { timeout: 10000 });
    await expect(page.getByRole("heading", { name: "Sign in to MicroInsight" })).toBeVisible();

    // Assert unauthenticated access to / is blocked by App Shell guard and redirected
    await page.goto("/");
    await page.waitForURL("**/login?next=%2F", { timeout: 10000 });
    await expect(page.getByRole("heading", { name: "Sign in to MicroInsight" })).toBeVisible();
  });

  test("2. Wrong password rejects with generic message (Anti-Enumeration)", async ({
    page,
    request,
  }) => {
    const timestamp = Date.now();
    const testEmail = `registered.${timestamp}@example.com`;
    const testPassword = "ValidPassword123!";

    // Register and verify user so account exists
    await request.post("/api/v1/auth/register", {
      data: { email: testEmail, password: testPassword },
    });
    const outboxRes = await request.get("/api/v1/auth/test-outbox");
    const outbox = await outboxRes.json();
    const emailMsg = outbox
      .reverse()
      .find((m: any) => m.to_email === testEmail.toLowerCase());
    if (emailMsg?.token) {
      await request.post("/api/v1/auth/verify-email", {
        data: { token: emailMsg.token },
      });
    }

    await page.goto("/login");

    // Attempt login with valid email and invalid password
    await page.fill("#login-email", testEmail);
    await page.fill("#login-password", "WrongPassword123!");
    await page.getByRole("button", { name: "Sign in" }).click();

    // Generic error message preventing enumeration
    const alert = getAlert(page);
    await expect(alert).toBeVisible();
    await expect(alert).toContainText("Invalid email or password");

    // Attempt login with completely unknown email
    await page.fill("#login-email", `nonexistent.${Date.now()}@domain.com`);
    await page.fill("#login-password", "WrongPassword123!");
    await page.getByRole("button", { name: "Sign in" }).click();

    // Ensure error message is identical
    await expect(alert).toContainText("Invalid email or password");
  });

  test("3. Account lockout on repeated failures returns 429 message", async ({
    page,
  }) => {
    await page.goto("/login");
    const targetEmail = `lockout.${Date.now()}@example.com`;

    // Trigger consecutive failed login attempts to breach the 5-attempt threshold
    for (let i = 0; i < 6; i++) {
      await page.fill("#login-email", targetEmail);
      await page.fill("#login-password", "IncorrectPassword123!");
      await page.getByRole("button", { name: "Sign in" }).click();
      await page.waitForTimeout(300);
    }

    // Assert 429 lockout response message is handled gracefully
    const alert = getAlert(page);
    await expect(alert).toBeVisible();
    await expect(alert).toContainText(/Too many failed login attempts|locked/i);
  });

  test("4. Expired or invalid password reset token displays error state", async ({
    page,
  }) => {
    const invalidToken = "expired_or_invalid_token_999999";
    await page.goto(`/reset-password?token=${invalidToken}`);

    await expect(page.getByRole("heading", { name: "Create new password" })).toBeVisible();

    // Capture screenshots of /reset-password
    await captureThemedScreenshots(page, "04-reset-password");

    // Attempt password reset
    await page.fill("#new-password", "BrandNewP@ssw0rd2026!");
    await page.fill("#confirm-password", "BrandNewP@ssw0rd2026!");
    await page.getByRole("button", { name: "Update Password" }).click();

    // Assert error state
    const alert = getAlert(page);
    await expect(alert).toBeVisible();
    await expect(alert).toContainText(
      /The password reset token is invalid or has expired/i
    );
  });

  test("5. Open-redirect attempt (?next=https://evil.com) is sanitized to /", async ({
    page,
    request,
  }) => {
    const timestamp = Date.now();
    const userEmail = `openredirect.${timestamp}@example.com`;
    const userPassword = "SecureP@ssw0rd2026!";

    // Register and verify user
    await request.post("/api/v1/auth/register", {
      data: { email: userEmail, password: userPassword },
    });
    const outboxRes = await request.get("/api/v1/auth/test-outbox");
    const outbox = await outboxRes.json();
    const emailMsg = outbox
      .reverse()
      .find((m: any) => m.to_email === userEmail.toLowerCase());
    expect(emailMsg?.token).toBeTruthy();
    await request.post("/api/v1/auth/verify-email", {
      data: { token: emailMsg.token },
    });

    // Attempt open-redirect attack
    await page.goto("/login?next=https://evil.com");
    await expect(page.getByRole("heading", { name: "Sign in to MicroInsight" })).toBeVisible();

    // Log in with valid credentials
    await page.fill("#login-email", userEmail);
    await page.fill("#login-password", userPassword);
    await page.getByRole("button", { name: "Sign in" }).click();

    // Ensure user lands safely on the local app shell and is not redirected to evil.com
    await page.waitForURL("**/", { timeout: 10000 });
    expect(page.url()).not.toContain("evil.com");
    expect(new URL(page.url()).pathname).toBe("/");
    await expect(page.getByText("System Degraded")).toBeVisible();
  });

  test("6. Member attempting Owner-only action is rejected with 403 Forbidden", async ({
    page,
    request,
  }) => {
    const timestamp = Date.now();
    const ownerEmail = `orgowner.${timestamp}@example.com`;
    const ownerPassword = "SecureP@ssw0rd2026!";
    const memberEmail = `orgmember.${timestamp}@example.com`;
    const memberPassword = "MemberP@ssw0rd2026!";

    // 1. Create and verify Owner
    const ownerReg = await request.post("/api/v1/auth/register", {
      data: { email: ownerEmail, password: ownerPassword, full_name: "Owner User" },
    });
    expect(ownerReg.ok()).toBeTruthy();

    const outboxRes1 = await request.get("/api/v1/auth/test-outbox");
    const outbox1 = await outboxRes1.json();
    const ownerMsg = outbox1
      .reverse()
      .find((m: any) => m.to_email === ownerEmail.toLowerCase());
    expect(ownerMsg?.token).toBeTruthy();
    await request.post("/api/v1/auth/verify-email", {
      data: { token: ownerMsg.token },
    });

    // 2. Create and verify Member user
    const memberReg = await request.post("/api/v1/auth/register", {
      data: { email: memberEmail, password: memberPassword, full_name: "Member Bob" },
    });
    expect(memberReg.ok()).toBeTruthy();

    const outboxRes2 = await request.get("/api/v1/auth/test-outbox");
    const outbox2 = await outboxRes2.json();
    const memberMsg = outbox2
      .reverse()
      .find((m: any) => m.to_email === memberEmail.toLowerCase());
    expect(memberMsg?.token).toBeTruthy();
    await request.post("/api/v1/auth/verify-email", {
      data: { token: memberMsg.token },
    });

    // 3. Owner logs in via API to invite Member to their organization
    const ownerLoginRes = await request.post("/api/v1/auth/login", {
      data: { email: ownerEmail, password: ownerPassword },
    });
    expect(ownerLoginRes.ok()).toBeTruthy();
    const ownerData = await ownerLoginRes.json();
    const ownerCsrf = ownerData.csrf_token;

    // Owner invites Member
    const inviteRes = await request.post("/api/v1/orgs/invites", {
      data: { email: memberEmail, role: "Member" },
      headers: { "x-csrf-token": ownerCsrf },
    });
    expect(inviteRes.ok()).toBeTruthy();

    // Fetch invite token from outbox
    const outboxRes3 = await request.get("/api/v1/auth/test-outbox");
    const outbox3 = await outboxRes3.json();
    const inviteMsg = outbox3
      .reverse()
      .find((m: any) => m.to_email === memberEmail.toLowerCase() && m.token);
    expect(inviteMsg?.token).toBeTruthy();

    // 4. Member logs in via API and accepts invite
    const memberLoginRes = await request.post("/api/v1/auth/login", {
      data: { email: memberEmail, password: memberPassword },
    });
    expect(memberLoginRes.ok()).toBeTruthy();
    const memberData = await memberLoginRes.json();
    const memberCsrf = memberData.csrf_token;

    const acceptRes = await request.post(
      `/api/v1/orgs/invites/${inviteMsg.token}/accept`,
      { headers: { "x-csrf-token": memberCsrf } }
    );
    expect(acceptRes.ok()).toBeTruthy();

    // 5. In browser: Log in as Member Bob
    await page.goto("/login");
    await page.fill("#login-email", memberEmail);
    await page.fill("#login-password", memberPassword);
    await page.getByRole("button", { name: "Sign in" }).click();

    // Reach App Shell
    await page.waitForURL("**/", { timeout: 10000 });
    await expect(page.getByRole("banner").getByText("Overview")).toBeVisible();

    // Navigate to Workspace Settings tab in Sidebar
    await page.getByRole("button", { name: "Settings" }).click();

    // Verify Bob is recognized as a Member and Member Notice is rendered
    await expect(page.getByText("Role: Member")).toBeVisible();
    await expect(page.getByText("Member Permissions Notice:")).toBeVisible();

    // Attempt Owner-only action: Generate Ingestion API Key as Member
    await page.fill("#keyNameInput", "unauthorized-member-key");
    await page.getByRole("button", { name: "Generate API Key" }).click();

    // Backend enforces require_owner_session and responds with 403 Forbidden
    const actionAlert = getAlert(page);
    await expect(actionAlert).toBeVisible();
    await expect(actionAlert).toContainText(
      "Permission denied: Only organization owners can generate API keys."
    );

    // Capture screenshots of Workspace Settings showing Member restriction banner
    await captureThemedScreenshots(page, "05-member-rbac-restricted");
  });

  test("7. Static Auth Pages: Forgot Password and Accept Invite empty states", async ({
    page,
  }) => {
    // /forgot-password
    await page.goto("/forgot-password");
    await expect(page.getByRole("heading", { name: "Reset your password" })).toBeVisible();
    await captureThemedScreenshots(page, "06-forgot-password");

    // /accept-invite without token (empty state)
    await page.goto("/accept-invite");
    await expect(page.getByRole("heading", { name: "Team Invitation" })).toBeVisible();
    await expect(page.getByText("Sign in to accept this invitation")).toBeVisible();
    await captureThemedScreenshots(page, "07-accept-invite-empty");
  });
});
