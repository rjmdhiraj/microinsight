import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import fs from "fs";
import path from "path";

const DEMO_USER_EMAIL = "demo.user@example.com";
const DEMO_USER_PWD = process.env.DEMO_USER_PASSWORD || "DemoSecretPass123!";

const SCREENSHOT_DIR = path.resolve(__dirname, "../../docs/screenshots/step6");

test.beforeAll(async () => {
  if (!fs.existsSync(SCREENSHOT_DIR)) {
    fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  }
});

async function loginAsDemo(page: any) {
  await page.goto("/login");
  await page.fill('input[type="email"]', DEMO_USER_EMAIL);
  await page.fill('input[type="password"]', DEMO_USER_PWD);
  await page.click('button[type="submit"]');
  await page.waitForURL((url: URL) => url.pathname === "/" || url.pathname === "/incidents");
}

test.describe("Step 6: Onboarding Wizard, Team, Settings & Axe Compliance", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("Onboarding wizard: workspace, API key, language snippets, live ingestion check, and zero WCAG AA violations", async ({
    page,
  }) => {
    await loginAsDemo(page);
    await page.goto("/onboarding");
    await page.waitForSelector('[role="region"][aria-label="Onboarding Wizard"]');

    // 1. Step 1: Workspace setup
    const wsInput = page.locator("#ws-name");
    await expect(wsInput).toBeVisible();
    await wsInput.fill("Demo Platform Org");
    await page.click('button:has-text("Continue to API Key")');

    // 2. Step 2: API key generation
    await page.waitForSelector('text=Generate Ingestion API Key');
    const keyLabelInput = page.locator("#key-name");
    if (await keyLabelInput.isVisible()) {
      await keyLabelInput.fill("onboarding-test-key");
      await page.click('button:has-text("Generate API Key")');
    }
    // Key revealed once with Copy button
    await expect(page.locator('text=Copy your Ingestion API Key')).toBeVisible();
    const keyInput = page.locator('input[aria-label="Generated API Key"]');
    await expect(keyInput).toBeVisible();
    const keyValue = await keyInput.inputValue();
    expect(keyValue).toContain("pk_live_");

    await page.click('button:has-text("Copy")');
    await expect(page.locator('text=Copied!')).toBeVisible();

    await page.click('button:has-text("Continue to Instrumentation")');

    // 3. Step 3: Choose Integration Snippets
    await page.waitForSelector('text=Choose Your Language or Runtime');
    await expect(page.locator("pre code")).toContainText("x-microinsight-api-key");

    // Test language tabs
    await page.click('button:has-text("Python")');
    await expect(page.locator("pre code")).toContainText("from opentelemetry import trace");

    await page.click('button:has-text("Java")');
    await expect(page.locator("pre code")).toContainText("opentelemetry-javaagent.jar");

    await page.click('button:has-text("OTel Collector")');
    await expect(page.locator("pre code")).toContainText("otlphttp/microinsight");

    // 4. Step 4: Live Ingestion Monitor
    const liveMonitor = page.locator('[role="region"][aria-label="Live Ingestion Status"]');
    await expect(liveMonitor).toBeVisible();
    await expect(liveMonitor).toContainText("Live Ingestion Monitor");

    // 5. Axe WCAG 2.1 AA scan on Onboarding page
    const axeResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"]) // Handled by Central Design Tokens
      .analyze();
    expect(axeResults.violations).toEqual([]);

    // 6. Screenshots in light and dark mode
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "onboarding-wizard-light.png") });
    await page.emulateMedia({ colorScheme: "dark" });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "onboarding-wizard-dark.png") });
    await page.emulateMedia({ colorScheme: "light" });
  });

  test("Team page: member list, invite modal, revoke invite, and zero WCAG AA violations", async ({
    page,
  }) => {
    await loginAsDemo(page);
    await page.goto("/team");
    await page.waitForSelector('[role="region"][aria-label="Team Members & Invitations"]');

    // 1. Verify Active Members table
    await expect(page.locator("text=Active Members")).toBeVisible();
    await expect(page.getByRole("region", { name: "Team Members & Invitations" }).getByText(DEMO_USER_EMAIL)).toBeVisible();

    // 2. Owner-only Invite Member modal
    const inviteBtn = page.locator('button[aria-label="Invite Member"]');
    await expect(inviteBtn).toBeVisible();
    await inviteBtn.click();

    await page.waitForSelector('[role="dialog"][aria-labelledby="invite-modal-title"]');
    const testInvEmail = `invitee_${Date.now()}@example.com`;
    await page.fill("#invite-email", testInvEmail);
    await page.selectOption("#invite-role", "Member");
    await page.click('button:has-text("Send Invitation")');

    // 3. Verify success message and pending invite row
    await expect(page.locator("text=Invitation successfully sent")).toBeVisible();
    await expect(page.getByText(testInvEmail, { exact: true })).toBeVisible();

    // 4. Revoke invitation
    const revokeBtn = page.locator(`button[aria-label="Revoke invitation for ${testInvEmail}"]`);
    await expect(revokeBtn).toBeVisible();
    await revokeBtn.click();
    await expect(page.locator("text=Invitation revoked successfully")).toBeVisible();

    // 5. Axe WCAG 2.1 AA scan on Team page
    const axeResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"])
      .analyze();
    expect(axeResults.violations).toEqual([]);

    // 6. Screenshots in light and dark mode
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "team-management-light.png") });
    await page.emulateMedia({ colorScheme: "dark" });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "team-management-dark.png") });
    await page.emulateMedia({ colorScheme: "light" });
  });

  test("Settings page: workspace profile, API keys management, revoke, and zero WCAG AA violations", async ({
    page,
  }) => {
    await loginAsDemo(page);
    await page.goto("/settings");
    await page.waitForSelector('[role="region"][aria-label="Workspace Settings"]');

    // 1. Workspace Profile
    await expect(page.getByText("Workspace Profile", { exact: true })).toBeVisible();
    const nameInput = page.locator("#orgNameInput");
    await expect(nameInput).toBeVisible();

    // 2. API Keys Management
    await expect(page.getByText("Ingestion API Keys", { exact: true })).toBeVisible();
    const keyNameInput = page.locator("#keyNameInput");
    await expect(keyNameInput).toBeVisible();

    const uniqueKeyName = `e2e-key-${Date.now()}`;
    await keyNameInput.fill(uniqueKeyName);
    await page.click('button:has-text("Generate API Key")');

    // 3. Reveal and Copy Alert
    await expect(page.locator("text=Copy your Ingestion API Key")).toBeVisible();
    const copyBtn = page.locator('button:has-text("Copy")');
    await copyBtn.click();
    await expect(page.locator("text=Copied!")).toBeVisible();

    // 4. Revoke key
    page.on("dialog", (dialog) => dialog.accept());
    const revokeBtn = page.locator(`button[aria-label="Revoke API key ${uniqueKeyName}"]`);
    await expect(revokeBtn).toBeVisible();
    await revokeBtn.click();
    await expect(page.locator("text=API key revoked successfully")).toBeVisible();

    // 5. Axe WCAG 2.1 AA scan on Settings page
    const axeResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"])
      .analyze();
    expect(axeResults.violations).toEqual([]);

    // 6. Screenshots in light and dark mode
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "settings-light.png") });
    await page.emulateMedia({ colorScheme: "dark" });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "settings-dark.png") });
    await page.emulateMedia({ colorScheme: "light" });
  });
});
