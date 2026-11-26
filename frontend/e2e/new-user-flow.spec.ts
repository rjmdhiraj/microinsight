import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { testDb } from "./helpers/test-db";

test.describe("Step 6 & Task 10: Complete New-User Journey & Verification", () => {
  test.setTimeout(90000);
  test.use({ viewport: { width: 1440, height: 900 } });

  test("New-user onboarding flow: /signup -> email verify -> wizard -> live OTLP dispatch -> service discovery -> axe scans", async ({
    page,
    request,
  }) => {
    const timestamp = Date.now();
    const newUserEmail = `newuser.${timestamp}@example.com`;
    const newUserPassword = "SecureNewUser2026!";
    const orgName = `Retail Platform ${timestamp}`;

    // 1. Navigate to /signup
    await page.goto("/signup");
    await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();

    await page.fill("#org-name", orgName);
    await page.fill("#full-name", "Jordan NewUser");
    await page.fill("#work-email", newUserEmail);
    await page.fill("#signup-password", newUserPassword);

    await page.getByRole("button", { name: "Create workspace" }).click();

    // 2. Check inbox notification
    await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();

    // Retrieve verification token from Mailpit API or testDb outbox
    let token: string | null = null;
    try {
      const mailpitRes = await request.get("http://127.0.0.1:8025/api/v1/messages");
      if (mailpitRes.ok()) {
        const data = await mailpitRes.json();
        const msg = (data.messages || []).find((m: any) =>
          (m.To || []).some((to: any) => to.Address === newUserEmail)
        );
        if (msg) {
          const detailRes = await request.get(`http://127.0.0.1:8025/api/v1/message/${msg.ID}`);
          const detail = await detailRes.json();
          const match = detail.Text?.match(/token=([a-zA-Z0-9_-]+)/);
          if (match) token = match[1];
        }
      }
    } catch {
      // Fallback to testDb outbox helper
    }

    if (!token) {
      const emailRecord = testDb.getLatestEmail(newUserEmail);
      token = emailRecord?.token || null;
    }
    expect(token).toBeTruthy();

    // 3. Verify email
    await page.goto(`/verify-email?token=${token}`);
    await expect(
      page.getByText("Your email address has been verified successfully.")
    ).toBeVisible({ timeout: 10000 });

    // 4. Log in
    await page.getByRole("link", { name: "Continue to Login" }).click();
    await page.waitForURL("**/login");
    await page.fill('input[type="email"]', newUserEmail);
    await page.fill('input[type="password"]', newUserPassword);
    await page.click('button[type="submit"]');
    await page.waitForURL((url: URL) => url.pathname === "/" || url.pathname === "/onboarding" || url.pathname === "/incidents");

    // 5. Navigate to /onboarding wizard
    await page.goto("/onboarding");
    await page.waitForSelector('[role="region"][aria-label="Onboarding Wizard"]');

    // Step 1: Workspace setup
    const wsInput = page.locator("#ws-name");
    await expect(wsInput).toBeVisible();
    await wsInput.fill(orgName);
    await page.click('button:has-text("Continue to API Key")');

    // Step 2: Generate API Key
    await page.waitForSelector("text=Generate Ingestion API Key");
    const keyLabelInput = page.locator("#key-name");
    if (await keyLabelInput.isVisible()) {
      await keyLabelInput.fill("sample-app-key");
      await page.click('button:has-text("Generate API Key")');
    }
    await expect(page.locator("text=Copy your Ingestion API Key")).toBeVisible();
    const keyInput = page.locator('input[aria-label="Generated API Key"]');
    const generatedApiKey = await keyInput.inputValue();
    expect(generatedApiKey).toContain("pk_live_");

    await page.click('button:has-text("Continue to Instrumentation")');

    // Step 3: Choose Integration Snippets
    await page.waitForSelector("text=Choose Your Language or Runtime");
    await expect(page.locator("pre code")).toContainText("x-microinsight-api-key");

    // Step 4: Send REAL OTLP spans from sample app via HTTP gateway
    testDb.sendOtlpSpans(generatedApiKey);

    // Wait for buffer flush and Live Ingestion Monitor to transition to success
    await expect(page.locator("text=Telemetry ingested successfully!")).toBeVisible({
      timeout: 15000,
    });
    await expect(page.locator("text=ecommerce-checkout")).toBeVisible();

    // 6. Axe Accessibility Scans on /onboarding, /team, and /settings
    const onboardingAxe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"])
      .analyze();
    expect(onboardingAxe.violations).toEqual([]);

    await page.goto("/team");
    await page.waitForSelector('[role="region"][aria-label="Team Members & Invitations"]');
    const teamAxe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"])
      .analyze();
    expect(teamAxe.violations).toEqual([]);

    await page.goto("/settings");
    await page.waitForSelector('[role="region"][aria-label="Workspace Settings"]');
    const settingsAxe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"])
      .analyze();
    expect(settingsAxe.violations).toEqual([]);

    // 7. Cleanup created user and org
    const uid = testDb.getUserId(newUserEmail);
    if (uid) {
      testDb.cleanupById(null, [uid]);
    }
  });
});
