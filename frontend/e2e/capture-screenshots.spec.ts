import { test, expect } from "@playwright/test";
import * as path from "path";
import { testDb } from "./helpers/test-db";

const SCREENSHOT_DIR = path.resolve(__dirname, "../../docs/screenshots/step3");
const STEP4_SCREENSHOT_DIR = path.resolve(__dirname, "../../docs/screenshots/step4");

const RUN_ID = Date.now();
const TEST_OWNER_EMAIL = `screenshots_owner_${RUN_ID}@example.com`;
const TEST_OWNER_PWD = "ScreenshotsPass123!";
const TEST_MEMBER_EMAIL = `screenshots_member_${RUN_ID}@example.com`;
const TEST_MEMBER_PWD = "ScreenshotsPass123!";

let seededOrgId: string | null = null;
let seededOwnerId: string | null = null;
let seededMemberId: string | null = null;

test.beforeAll(async () => {
  const seed = testDb.seedTestOrg({
    orgName: "Screenshot Capture Org",
    orgSlug: `screenshot-org-${Date.now()}`,
    ownerEmail: TEST_OWNER_EMAIL,
    ownerPwd: TEST_OWNER_PWD,
    memberEmail: TEST_MEMBER_EMAIL,
    memberPwd: TEST_MEMBER_PWD,
  });
  seededOrgId = seed.org_id;
  seededOwnerId = seed.owner_id;
  seededMemberId = seed.member_id;
});

test.afterAll(async () => {
  testDb.cleanupById(seededOrgId, [seededOwnerId, seededMemberId].filter(Boolean) as string[]);
});

async function loginAs(page: any, email: string, pwd: string) {
  await page.goto("/login");
  await page.fill('input[type="email"]', email);
  await page.fill('input[type="password"]', pwd);
  await page.click('button[type="submit"]');
  await page.waitForURL((url: URL) => url.pathname === "/" || url.pathname === "/incidents");
  await expect(page.locator("body")).toBeVisible();
}

test.describe("Standalone Screenshot Generation Script", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("Capture 1440x900 screenshots in light and dark mode", async ({ page }) => {
    await loginAs(page, TEST_OWNER_EMAIL, TEST_OWNER_PWD);

    // 1. Incidents List - Light Mode
    await page.click('button[data-nav="incidents"]');
    await expect(page.locator("h1:has-text('Incidents & Root Cause Analysis')")).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "incidents-list-light.png"), fullPage: false });

    // 2. Incidents List - Dark Mode
    await page.click('button[aria-label="Toggle light/dark color theme"]');
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "incidents-list-dark.png"), fullPage: false });

    // 3. Incident Detail - Dark Mode
    await page.click("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service");
    await expect(page.locator("h1:has-text('Critical Latency Spike & Connection Pool Exhaustion on payment-service')")).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "incident-detail-dark.png"), fullPage: false });

    // 4. Incident Detail - Light Mode
    await page.click('button[aria-label="Toggle light/dark color theme"]');
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "incident-detail-light.png"), fullPage: false });

    // 5. Confidence Popover - Light Mode
    await page.click('button:has-text("94%")');
    await expect(page.locator("h2:has-text('Confidence Score Calculation')")).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "confidence-popover-light.png"), fullPage: false });
    await page.click('button:has-text("Done")');

    // 6. Low Confidence Incident - Light Mode
    await page.click('button:has-text("Back to Incidents")');
    await page.click("text=Intermittent Cache Latency Fluctuations on order-service");
    await expect(page.locator("text=Further investigation required: Confidence score is below threshold (40%).")).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "incident-low-conf-light.png"), fullPage: false });

    // 7. Overview - Light Mode
    await page.click('button[data-nav="overview"]');
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(STEP4_SCREENSHOT_DIR, "overview-light.png"), fullPage: false });

    // 8. Overview - Dark Mode
    await page.click('button[aria-label="Toggle light/dark color theme"]');
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(STEP4_SCREENSHOT_DIR, "overview-dark.png"), fullPage: false });

    // 9. Topology - Dark Mode
    await page.click('button[data-nav="topology"]');
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(STEP4_SCREENSHOT_DIR, "topology-dark.png"), fullPage: false });

    // 10. Topology - Light Mode
    await page.click('button[aria-label="Toggle light/dark color theme"]');
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(STEP4_SCREENSHOT_DIR, "topology-light.png"), fullPage: false });
  });
});
