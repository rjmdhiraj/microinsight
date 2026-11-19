import { test, expect, Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import * as path from "path";
import { testDb } from "./helpers/test-db";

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

const trackedEmails: string[] = [];

test.describe("MicroInsight Authentication & Security E2E", () => {
  test.beforeEach(async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
  });

  test.afterAll(async () => {
    // Clean up test users and organizations created during test runs strictly by exact ID
    const userIds: string[] = [];
    for (const email of trackedEmails) {
      const uid = testDb.getUserId(email);
      if (uid && !userIds.includes(uid)) {
        userIds.push(uid);
      }
    }
    if (userIds.length > 0) {
      testDb.cleanupById(null, userIds);
    }
  });

  test("1. Sign up -> Verify via mock outbox -> Log in -> Reach app shell -> Assert no sensitive storage -> Log out", async ({
    page,
    request,
  }) => {
    const timestamp = Date.now();
    const ownerEmail = `owner.${timestamp}@example.com`;
    const ownerPassword = "SecureP@ssw0rd2026!";
    trackedEmails.push(ownerEmail);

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

    // Retrieve verification token directly from test Redis outbox
    const emailMsg = testDb.getLatestEmail(ownerEmail);
    expect(emailMsg).toBeDefined();
    expect(emailMsg?.token).toBeTruthy();

    const verificationToken = emailMsg!.token!;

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

    // Follow-up Item (4): Assert localStorage and sessionStorage hold no email, token, or session value
    const storageState = await page.evaluate(() => {
      const getStorageEntries = (storage: Storage) => {
        const entries: Record<string, string> = {};
        for (let i = 0; i < storage.length; i++) {
          const k = storage.key(i);
          if (k) entries[k] = storage.getItem(k) || "";
        }
        return entries;
      };
      return {
        local: getStorageEntries(window.localStorage),
        session: getStorageEntries(window.sessionStorage),
      };
    });

    const combinedEntries = { ...storageState.local, ...storageState.session };
    for (const [key, val] of Object.entries(combinedEntries)) {
      const lowerKey = key.toLowerCase();
      const lowerVal = String(val).toLowerCase();
      expect(lowerKey).not.toContain("token");
      expect(lowerKey).not.toContain("password");
      expect(lowerKey).not.toContain("email");
      expect(lowerKey).not.toContain("session");
      expect(lowerVal).not.toContain(ownerEmail.toLowerCase());
      expect(lowerVal).not.toContain("bearer");
    }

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
    trackedEmails.push(testEmail);

    // Register and verify user so account exists
    await request.post("/api/v1/auth/register", {
      data: { email: testEmail, password: testPassword },
    });
    const emailMsg = testDb.getLatestEmail(testEmail);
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

  test("3. Account lockout on repeated failures returns 429, second email not locked, lock expires", async ({
    page,
    request,
  }) => {
    const timestamp = Date.now();
    const targetEmail = `lockout.${timestamp}@example.com`;
    const secondEmail = `second.${timestamp}@example.com`;
    const validPassword = "SecureP@ssw0rd2026!";
    trackedEmails.push(targetEmail, secondEmail);

    // Register and verify second user
    await request.post("/api/v1/auth/register", {
      data: { email: secondEmail, password: validPassword },
    });
    const msg = testDb.getLatestEmail(secondEmail);
    if (msg?.token) {
      await request.post("/api/v1/auth/verify-email", { data: { token: msg.token } });
    }

    await page.goto("/login");

    // Trigger consecutive failed login attempts for targetEmail to breach the 5-attempt threshold
    for (let i = 0; i < 6; i++) {
      await page.fill("#login-email", targetEmail);
      await page.fill("#login-password", "IncorrectPassword123!");
      await page.getByRole("button", { name: "Sign in" }).click();
      await page.waitForTimeout(250);
    }

    // Assert 429 lockout response message is handled gracefully
    const alert = getAlert(page);
    await expect(alert).toBeVisible();
    await expect(alert).toContainText(/Too many failed login attempts|locked/i);

    // Follow-up Item (6a): Second email from the same client IP is NOT locked out
    await page.fill("#login-email", secondEmail);
    await page.fill("#login-password", validPassword);
    await page.getByRole("button", { name: "Sign in" }).click();

    // Second user successfully logs in and lands on App Shell
    await page.waitForURL("**/", { timeout: 10000 });
    await expect(page.getByRole("banner").getByText("Overview")).toBeVisible();

    // Log out second user
    const userMenuButton = page.getByRole("button", { name: "User account menu" });
    await userMenuButton.click();
    await page.getByRole("menuitem", { name: "Sign out" }).click();
    await page.waitForURL("**/login", { timeout: 10000 });

    // Follow-up Item (6b): Lockout expiration allows login attempts again via direct Redis clear
    testDb.clearLockout(targetEmail);

    // Attempt login with targetEmail after lock expiry -> receives 401 invalid password instead of 429 lockout
    await page.fill("#login-email", targetEmail);
    await page.fill("#login-password", "IncorrectPassword123!");
    await page.getByRole("button", { name: "Sign in" }).click();

    const postExpiryAlert = getAlert(page);
    await expect(postExpiryAlert).toBeVisible();
    await expect(postExpiryAlert).toContainText("Invalid email or password");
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

  test("5. Reset token reuse and true expiry enforcement (DB verified)", async ({
    request,
  }) => {
    // Follow-up Item (5): Reset-token tests for reuse and true expiry (setting expiry in DB)
    const timestamp = Date.now();
    const userEmail = `reset.test.${timestamp}@example.com`;
    trackedEmails.push(userEmail);
    const initialPassword = "InitialPassword123!";
    const newPassword1 = "NewSecurePassword123!";
    const newPassword2 = "AnotherSecurePassword123!";

    // Register and verify user
    await request.post("/api/v1/auth/register", {
      data: { email: userEmail, password: initialPassword },
    });
    const verifyMsg = testDb.getLatestEmail(userEmail);
    await request.post("/api/v1/auth/verify-email", { data: { token: verifyMsg?.token } });

    // Request password reset token 1
    await request.post("/api/v1/auth/password-reset-request", { data: { email: userEmail } });
    const resetMsg1 = testDb.getLatestEmail(userEmail);
    expect(resetMsg1?.token).toBeTruthy();
    const token1 = resetMsg1!.token!;

    // Use token 1 once -> Success (200)
    const resetRes1 = await request.post("/api/v1/auth/password-reset-confirm", {
      data: { token: token1, new_password: newPassword1 },
    });
    expect(resetRes1.ok()).toBeTruthy();

    // Attempt reuse of token 1 -> Rejection (400 Bad Request)
    const reuseRes = await request.post("/api/v1/auth/password-reset-confirm", {
      data: { token: token1, new_password: newPassword2 },
    });
    expect(reuseRes.status()).toBe(400);
    const reuseData = await reuseRes.json();
    expect(reuseData.detail).toContain("Invalid, expired, or already used");

    // Request password reset token 2
    await request.post("/api/v1/auth/password-reset-request", { data: { email: userEmail } });
    const resetMsg2 = testDb.getLatestEmail(userEmail);
    expect(resetMsg2?.token).toBeTruthy();
    const token2 = resetMsg2!.token!;

    // Set token 2 expiry in DB to 1 hour in the past via direct DB helper
    testDb.expireToken(userEmail, "password_reset");

    // Attempt password reset with expired token 2 -> Rejection (400 Bad Request)
    const expiredAttempt = await request.post("/api/v1/auth/password-reset-confirm", {
      data: { token: token2, new_password: newPassword2 },
    });
    expect(expiredAttempt.status()).toBe(400);
    const expiredData = await expiredAttempt.json();
    expect(expiredData.detail).toContain("Invalid, expired, or already used");
  });

  test("6. Open-redirect attempt (?next=https://evil.com) is sanitized to /", async ({
    page,
    request,
  }) => {
    const timestamp = Date.now();
    const userEmail = `openredirect.${timestamp}@example.com`;
    const userPassword = "SecureP@ssw0rd2026!";
    trackedEmails.push(userEmail);

    // Register and verify user
    await request.post("/api/v1/auth/register", {
      data: { email: userEmail, password: userPassword },
    });
    const emailMsg = testDb.getLatestEmail(userEmail);
    expect(emailMsg?.token).toBeTruthy();
    await request.post("/api/v1/auth/verify-email", {
      data: { token: emailMsg!.token },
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

  test("7. Member UI hides Owner-only controls, and backend returns 403 on direct request", async ({
    page,
    request,
  }) => {
    // Follow-up Item (3): Hide Owner-only controls from Members in UI, keeping backend 403 as real guard
    const timestamp = Date.now();
    const ownerEmail = `orgowner.${timestamp}@example.com`;
    const ownerPassword = "SecureP@ssw0rd2026!";
    const memberEmail = `orgmember.${timestamp}@example.com`;
    const memberPassword = "MemberP@ssw0rd2026!";
    trackedEmails.push(ownerEmail, memberEmail);

    // 1. Create and verify Owner
    await request.post("/api/v1/auth/register", {
      data: { email: ownerEmail, password: ownerPassword, full_name: "Owner User" },
    });
    const ownerMsg = testDb.getLatestEmail(ownerEmail);
    await request.post("/api/v1/auth/verify-email", { data: { token: ownerMsg?.token } });

    // 2. Create and verify Member user
    await request.post("/api/v1/auth/register", {
      data: { email: memberEmail, password: memberPassword, full_name: "Member Bob" },
    });
    const memberMsg = testDb.getLatestEmail(memberEmail);
    await request.post("/api/v1/auth/verify-email", { data: { token: memberMsg?.token } });

    // 3. Owner logs in via API to invite Member to organization
    const ownerLoginRes = await request.post("/api/v1/auth/login", {
      data: { email: ownerEmail, password: ownerPassword },
    });
    const ownerData = await ownerLoginRes.json();

    const inviteRes = await request.post("/api/v1/orgs/invites", {
      data: { email: memberEmail, role: "Member" },
      headers: { "x-csrf-token": ownerData.csrf_token },
    });
    expect(inviteRes.ok()).toBeTruthy();

    const inviteMsg = testDb.getLatestEmail(memberEmail);
    expect(inviteMsg?.token).toBeTruthy();

    // 4. In browser: Log in as Member Bob
    await page.goto("/login");
    await page.fill("#login-email", memberEmail);
    await page.fill("#login-password", memberPassword);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/", { timeout: 10000 });

    // 5. In browser: Accept the invitation to join Owner's organization
    await page.goto(`/accept-invite?token=${inviteMsg!.token}`);
    await expect(page.getByRole("heading", { name: "Accept Team Invitation" })).toBeVisible();
    await page.getByRole("button", { name: "Accept & Join Organization" }).click();
    await expect(page.getByRole("heading", { name: "Welcome to the Team" })).toBeVisible();
    await page.waitForURL("**/", { timeout: 10000 });

    // 6. Navigate to Workspace Settings tab in Sidebar
    await page.getByRole("button", { name: "Settings" }).click();

    // Verify Bob is recognized as a Member and Member Notice is rendered
    await expect(page.getByText("Role: Member")).toBeVisible();
    await expect(page.getByText("Member Permissions Notice:")).toBeVisible();

    // Assert Owner-only controls are HIDDEN in UI for Member
    await expect(page.getByRole("button", { name: "Generate API Key" })).not.toBeVisible();
    await expect(page.getByText("Only organization owners can generate or revoke ingestion API keys.")).toBeVisible();

    // Assert backend 403 guard enforces authorization if a Member tries direct POST /api/v1/api-keys
    const directApiAttempt = await page.evaluate(async () => {
      // Extract csrf token cookie
      const match = document.cookie.match(/(^|;\s*)csrf_token=([^;]*)/);
      const csrf = match ? decodeURIComponent(match[2]) : "";
      const res = await fetch("/api/v1/api-keys", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-csrf-token": csrf,
        },
        body: JSON.stringify({ name: "unauthorized-key" }),
      });
      return { status: res.status, body: await res.json() };
    });

    expect(directApiAttempt.status).toBe(403);
    expect(directApiAttempt.body.detail).toContain("Owner role required");

    // Capture screenshots of Workspace Settings showing Member restriction banner
    await captureThemedScreenshots(page, "05-member-rbac-restricted");
  });

  test("8. Full invitation flow: Owner invites -> outbox -> new user signs up and accepts -> Member role", async ({
    page,
    request,
  }) => {
    // Follow-up Item (7): Full invite flow (Owner invites -> outbox -> new user signs up and accepts -> appears as Member)
    const timestamp = Date.now();
    const ownerEmail = `inviteowner.${timestamp}@example.com`;
    const ownerPassword = "SecureP@ssw0rd2026!";
    const colleagueEmail = `colleague.${timestamp}@example.com`;
    const colleaguePassword = "ColleagueP@ssw0rd2026!";
    trackedEmails.push(ownerEmail, colleagueEmail);

    // 1. Owner registers and logs in
    await request.post("/api/v1/auth/register", {
      data: { email: ownerEmail, password: ownerPassword, full_name: "Team Lead" },
    });
    const ownerMsg = testDb.getLatestEmail(ownerEmail);
    await request.post("/api/v1/auth/verify-email", { data: { token: ownerMsg?.token } });

    const ownerLogin = await request.post("/api/v1/auth/login", {
      data: { email: ownerEmail, password: ownerPassword },
    });
    const ownerData = await ownerLogin.json();

    // 2. Owner invites new colleague
    const inviteRes = await request.post("/api/v1/orgs/invites", {
      data: { email: colleagueEmail, role: "Member" },
      headers: { "x-csrf-token": ownerData.csrf_token },
    });
    expect(inviteRes.ok()).toBeTruthy();

    // 3. Colleague receives invitation email in outbox
    const inviteMsg = testDb.getLatestEmail(colleagueEmail);
    expect(inviteMsg?.token).toBeTruthy();
    const inviteToken = inviteMsg!.token!;

    // 4. Colleague visits /accept-invite while unauthenticated
    await page.goto(`/accept-invite?token=${inviteToken}`);
    await expect(page.getByRole("heading", { name: "Team Invitation" })).toBeVisible();
    await expect(page.getByText("Sign in to accept this invitation")).toBeVisible();

    // 5. Colleague registers account and verifies email
    await request.post("/api/v1/auth/register", {
      data: { email: colleagueEmail, password: colleaguePassword, full_name: "Charlie Colleague" },
    });
    const verifyMsg = testDb.getLatestEmail(colleagueEmail);
    await request.post("/api/v1/auth/verify-email", { data: { token: verifyMsg?.token } });

    // 6. Colleague logs in via UI
    await page.goto("/login");
    await page.fill("#login-email", colleagueEmail);
    await page.fill("#login-password", colleaguePassword);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/", { timeout: 10000 });

    // 7. Colleague accepts invite via /accept-invite
    await page.goto(`/accept-invite?token=${inviteToken}`);
    await expect(page.getByRole("heading", { name: "Accept Team Invitation" })).toBeVisible();
    await page.getByRole("button", { name: "Accept & Join Organization" }).click();

    // Confirmation screen and redirect to workspace
    await expect(page.getByRole("heading", { name: "Welcome to the Team" })).toBeVisible();
    await page.waitForURL("**/", { timeout: 10000 });

    // 8. Colleague navigates to Settings and verifies role is Member
    await page.getByRole("button", { name: "Settings" }).click();
    await expect(page.getByText("Role: Member")).toBeVisible();
    await expect(page.getByText("Member Permissions Notice:")).toBeVisible();
  });

  test("9. Keyboard-only login navigation", async ({ page, request }) => {
    // Follow-up Item (8b): Keyboard-only login test
    const timestamp = Date.now();
    const userEmail = `keyboard.${timestamp}@example.com`;
    const userPassword = "SecureP@ssw0rd2026!";
    trackedEmails.push(userEmail);

    // Register and verify user
    await request.post("/api/v1/auth/register", {
      data: { email: userEmail, password: userPassword },
    });
    const msg = testDb.getLatestEmail(userEmail);
    await request.post("/api/v1/auth/verify-email", { data: { token: msg?.token } });

    await page.goto("/login");
    await expect(page.getByRole("heading", { name: "Sign in to MicroInsight" })).toBeVisible();

    // Focus email field
    await page.locator("#login-email").focus();
    await page.keyboard.type(userEmail);

    // Tab to password field
    await page.keyboard.press("Tab");
    await page.keyboard.type(userPassword);

    // Press Enter to submit the form via keyboard
    await page.keyboard.press("Enter");

    // Reach App Shell
    await page.waitForURL("**/", { timeout: 10000 });
    await expect(page.getByRole("banner").getByText("Overview")).toBeVisible();
  });

  test("10. Axe accessibility compliance on all auth pages (WCAG 2.1 AA)", async ({ page }) => {
    // Follow-up Item (8a): Axe accessibility scan for each auth page
    const authPages = [
      { path: "/signup", name: "Signup" },
      { path: "/login", name: "Login" },
      { path: "/forgot-password", name: "Forgot Password" },
      { path: "/reset-password?token=dummy_sample_token", name: "Reset Password" },
      { path: "/verify-email?token=dummy_sample_token", name: "Verify Email" },
      { path: "/accept-invite", name: "Accept Invite (Unauthenticated)" },
    ];

    for (const p of authPages) {
      await page.goto(p.path);
      await page.waitForTimeout(300);
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();

      // Violations should be zero
      expect(results.violations, `Axe accessibility violations found on ${p.name}`).toEqual([]);
    }
  });

  test("11. Static Auth Pages: Forgot Password and Accept Invite empty states", async ({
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
