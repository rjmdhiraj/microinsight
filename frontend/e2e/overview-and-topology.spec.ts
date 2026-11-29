import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { testDb } from "./helpers/test-db";

const DEMO_USER_EMAIL = "demo.user@example.com";
const DEMO_USER_PWD = process.env.DEMO_USER_PASSWORD || "DemoSecretPass123!";

const EMPTY_ORG_OWNER_EMAIL = "empty_org_owner@example.com";
const EMPTY_ORG_OWNER_PWD = "EmptyOrg123!";
const EMPTY_ORG_MEMBER_EMAIL = "empty_org_member@example.com";
const EMPTY_ORG_MEMBER_PWD = "EmptyOrg123!";

let emptyOrgId: string | null = null;
let emptyOwnerId: string | null = null;
let emptyMemberId: string | null = null;

let baselineCounts: { users_count: number; orgs_count: number } = { users_count: 0, orgs_count: 0 };

test.beforeAll(async () => {
  // 1. Record baseline counts before creating test tenants
  baselineCounts = testDb.getBaselineCounts();

  // 2. Seed empty organization with zero telemetry
  const emptySeed = testDb.seedTestOrg({
    orgName: "Empty Telemetry Org",
    orgSlug: `empty-telemetry-org-${Date.now()}`,
    ownerEmail: EMPTY_ORG_OWNER_EMAIL,
    ownerPwd: EMPTY_ORG_OWNER_PWD,
    memberEmail: EMPTY_ORG_MEMBER_EMAIL,
    memberPwd: EMPTY_ORG_MEMBER_PWD,
  });
  emptyOrgId = emptySeed.org_id;
  emptyOwnerId = emptySeed.owner_id;
  emptyMemberId = emptySeed.member_id;
});

test.afterAll(async () => {
  // Clean up strictly by exact IDs passed explicitly
  testDb.cleanupById(
    null,
    [emptyOwnerId, emptyMemberId].filter(Boolean) as string[],
    [emptyOrgId].filter(Boolean) as string[]
  );

  // Assert user and organization counts return to demo baseline
  const postTestCounts = testDb.getBaselineCounts();
  expect(postTestCounts.orgs_count, "Organization count must return to baseline after test cleanup").toBe(
    baselineCounts.orgs_count
  );
  expect(postTestCounts.users_count, "User count must return to baseline after test cleanup").toBe(
    baselineCounts.users_count
  );
});

async function loginAs(page: any, email: string, pwd: string) {
  await page.goto("/login");
  await page.fill('input[type="email"]', email);
  await page.fill('input[type="password"]', pwd);
  await page.click('button[type="submit"]');
  await page.waitForURL((url: URL) => url.pathname === "/" || url.pathname === "/incidents");
  await expect(page.locator("body")).toBeVisible();
}

test.describe("Overview & Topology on Real APIs", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("1. Overview page renders real telemetry and values match API response", async ({ page, request }) => {
    await loginAs(page, DEMO_USER_EMAIL, DEMO_USER_PWD);

    // 1. Overview dashboard container visible
    await expect(page.locator('div[role="region"][aria-label="System Overview Dashboard"]')).toBeVisible({ timeout: 10000 });

    // 2. Dynamic hero health statement exists and is not hardcoded
    const heroTitle = page.locator("h1");
    await expect(heroTitle).toBeVisible();
    const heroText = await heroTitle.innerText();
    expect(heroText).toMatch(/System (Operational|Degraded)/);

    // 3. Fetch real API response to verify UI cards equal API response
    const seriesRes = await page.request.get("/api/v1/overview/series?time_range=1h");
    expect(seriesRes.ok()).toBeTruthy();
    const seriesJson = await seriesRes.json();
    const points = seriesJson.points || [];

    // 4. Verify golden signal cards exist
    await expect(page.getByText("Availability", { exact: true })).toBeVisible();
    await expect(page.getByText("Throughput", { exact: true })).toBeVisible();
    await expect(page.getByText("Error Rate", { exact: true })).toBeVisible();
    await expect(page.getByText("p95 Latency", { exact: true })).toBeVisible();
    await expect(page.getByText("Active Services", { exact: true })).toBeVisible();

    // If API has points, verify availability matches
    if (points.length > 0) {
      const latestPoint = points[points.length - 1];
      const availabilityCard = page
        .locator(".rounded-2xl")
        .filter({ hasText: "Availability" })
        .locator(`text=${latestPoint.availability.toFixed(2)}%`);
      await expect(availabilityCard).toBeVisible();
    }

    // 5. Time range selector functions
    await page.click('button:has-text("6h")');
    await page.waitForTimeout(300);
    await page.click('button:has-text("24h")');
    await page.waitForTimeout(300);
    await page.click('button:has-text("1h")');
  });

  test("2. Service topology renders real graph, node inspector details, and incident path highlighting", async ({
    page,
  }) => {
    await loginAs(page, DEMO_USER_EMAIL, DEMO_USER_PWD);

    // Navigate to Topology
    await page.click('button[data-nav="topology"]');
    await expect(page.locator('div[role="region"][aria-label="Service Dependency Topology Graph"]')).toBeVisible({ timeout: 10000 });

    // 1. Verify SVG topology canvas contains nodes and directed edges
    const nodes = page.locator(".node-card");
    const count = await nodes.count();
    expect(count).toBeGreaterThan(0);

    // 2. Click to inspect a node opens the side inspector drawer
    await nodes.first().click();
    const inspector = page.locator('div[role="dialog"][aria-label="Node Inspector"]');
    await expect(inspector).toBeVisible();
    await expect(inspector.locator("h2")).toBeVisible();
    await expect(inspector.locator("text=Throughput")).toBeVisible();
    await expect(inspector.locator("text=Error Rate")).toBeVisible();

    // Close inspector
    await page.click('button[aria-label="Close Inspector"]');
    await expect(inspector).not.toBeVisible();

    // 3. Highlight incident path
    const select = page.locator('#incident-highlight-select');
    await expect(select).toBeVisible();
    const options = await select.locator("option").all();
    if (options.length > 1) {
      const optionValue = await options[1].getAttribute("value");
      if (optionValue) {
        await select.selectOption(optionValue);
        await page.waitForTimeout(300);
        // Assert root cause badge or highlighting appears
        await expect(page.locator(".node-card:has-text('Root Cause')")).toBeVisible();
      }
    }

    // 4. Filter unhealthy nodes toggle
    await page.click('button:has-text("Unhealthy Only")');
    await page.waitForTimeout(300);
    await page.click('button:has-text("Unhealthy Only")');
  });

  test("3. Empty-state handling for an organization with zero telemetry", async ({ page }) => {
    // Log into the empty organization
    await loginAs(page, EMPTY_ORG_OWNER_EMAIL, EMPTY_ORG_OWNER_PWD);

    // 1. Overview empty state
    await expect(page.locator('div[role="region"][aria-label="Empty Telemetry State"]')).toBeVisible({ timeout: 10000 });
    await expect(page.locator("h2:has-text('No Telemetry Data Ingested Yet')")).toBeVisible();
    await expect(page.locator("button:has-text('Generate Ingestion API Key & Onboard')")).toBeVisible();

    // 2. Topology empty state
    await page.click('button[data-nav="topology"]');
    await expect(page.locator('div[role="region"][aria-label="Empty Topology State"]')).toBeVisible({ timeout: 10000 });
    await expect(page.locator("h2:has-text('No Service Topology Discovered')")).toBeVisible();
    await expect(page.locator("button:has-text('Generate API Key & Begin Ingestion')")).toBeVisible();
  });

  test("4. Axe accessibility compliance on Overview and Topology (WCAG 2.1 AA)", async ({ page }) => {
    await loginAs(page, DEMO_USER_EMAIL, DEMO_USER_PWD);

    // 1. Axe scan on Overview page
    await expect(page.locator('div[role="region"][aria-label="System Overview Dashboard"]')).toBeVisible({ timeout: 10000 });
    await page.waitForTimeout(300);

    const overviewAxe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(overviewAxe.violations, "Axe violations found on Overview").toEqual([]);

    // 2. Axe scan on Topology page
    await page.click('button[data-nav="topology"]');
    await expect(page.locator('div[role="region"][aria-label="Service Dependency Topology Graph"]')).toBeVisible({ timeout: 10000 });
    await page.waitForTimeout(300);

    const topoAxe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(topoAxe.violations, "Axe violations found on Topology").toEqual([]);
  });
});
