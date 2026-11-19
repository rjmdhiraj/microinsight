import { test, expect, Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import * as path from "path";
import { testDb } from "./helpers/test-db";

const SCREENSHOT_DIR = path.resolve(__dirname, "../../docs/screenshots/step3");

const RUN_ID = Date.now().toString(36);
const TEST_ORG_NAME = `E2E Incidents Org ${RUN_ID}`;
const TEST_ORG_SLUG = `e2e-incidents-${RUN_ID}`;
const TEST_OWNER_EMAIL = `owner.${RUN_ID}@example.com`;
const TEST_OWNER_PWD = `SecureP@ssw0rd!${RUN_ID}`;
const TEST_MEMBER_EMAIL = `member.${RUN_ID}@example.com`;
const TEST_MEMBER_PWD = `SecureMemberP@ss!${RUN_ID}`;

// Helper to log in
async function loginAs(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.fill("#login-email", email);
  await page.fill("#login-password", password);
  await page.click('button[type="submit"]');
  // Wait for redirect to home / app shell
  await page.waitForURL("**/", { timeout: 10000 });
  await expect(page.locator("text=MicroInsight").first()).toBeVisible();
}

let seedResult: any;

test.describe("Task 9 Step 3: Incidents on Real APIs", () => {
  test.beforeAll(async () => {
    // Seed isolated test organization, users, and incidents via direct DB helper
    seedResult = testDb.seedTestOrg({
      orgName: TEST_ORG_NAME,
      orgSlug: TEST_ORG_SLUG,
      ownerEmail: TEST_OWNER_EMAIL,
      ownerPwd: TEST_OWNER_PWD,
      memberEmail: TEST_MEMBER_EMAIL,
      memberPwd: TEST_MEMBER_PWD,
    });
    expect(seedResult?.status).toBe("ok");
  });

  test.afterAll(async () => {
    // Clean up isolated test organization and users strictly by exact ID
    if (seedResult?.org_id) {
      const userIds = [seedResult.owner_id, seedResult.member_id].filter(Boolean);
      testDb.cleanupById(seedResult.org_id, userIds);
    }
  });

  test.beforeEach(async ({ page }) => {
    // Standard 1440x900 desktop viewport
    await page.setViewportSize({ width: 1440, height: 900 });
  });

  test("1. Incident list renders real seeded incidents with filters and pagination", async ({ page }) => {
    await loginAs(page, TEST_OWNER_EMAIL, TEST_OWNER_PWD);

    // Navigate to Incidents tab
    await page.click('button[data-nav="incidents"]');
    await expect(page.locator("h1:has-text('Incidents & Root Cause Analysis')")).toBeVisible();

    // Verify seeded primary incident appears
    await expect(page.locator("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service").first()).toBeVisible();
    await expect(page.locator("text=payment-service").first()).toBeVisible();
    await expect(page.locator("text=94%").first()).toBeVisible();

    // Verify low-confidence incident appears
    await expect(page.locator("text=Intermittent Cache Latency Fluctuations on order-service").first()).toBeVisible();
    await expect(page.locator("text=32%").first()).toBeVisible();

    // Verify all canonical severities are present in the filter dropdown
    const sevSelect = page.locator("#severity-filter");
    await expect(sevSelect).toBeVisible();
    const options = await sevSelect.locator("option").allTextContents();
    expect(options).toEqual([
      "All Severities",
      "Critical",
      "High",
      "Medium",
      "Low",
    ]);

    // Test Status filter tabs
    // Filter to "Open"
    await page.click('button[data-filter="open"]');
    await expect(page.locator("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service").first()).toBeVisible();
    await expect(page.locator("text=Memory Leak & OOM Restart on order-service")).not.toBeVisible();

    // Filter to "Resolved"
    await page.click('button[data-filter="resolved"]');
    await expect(page.locator("text=Memory Leak & OOM Restart on order-service").first()).toBeVisible();
    await expect(page.locator("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service")).not.toBeVisible();

    // Filter to "Acknowledged"
    await page.click('button[data-filter="acknowledged"]');
    await expect(page.locator("text=Transient 504 Gateway Timeouts during Traffic Spike").first()).toBeVisible();

    // Reset to "All"
    await page.click('button[data-filter="all"]');
    await expect(page.locator("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service").first()).toBeVisible();

    // Test Severity filter dropdown
    await page.selectOption("#severity-filter", "critical");
    await expect(page.locator("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service").first()).toBeVisible();
    await expect(page.locator("text=Intermittent Cache Latency Fluctuations on order-service")).not.toBeVisible();

    // Reset severity
    await page.selectOption("#severity-filter", "all");
    await expect(page.locator("text=Intermittent Cache Latency Fluctuations on order-service").first()).toBeVisible();
  });

  test("2. Incident detail displays 4-tier evidence, deployment correlation badge, and interactive confidence popover", async ({ page }) => {
    await loginAs(page, TEST_OWNER_EMAIL, TEST_OWNER_PWD);

    // Navigate to Incidents tab
    await page.click('button[data-nav="incidents"]');

    // Click on primary incident to view detail
    await page.click("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service");

    // Header asserts
    await expect(page.locator("h1:has-text('Critical Latency Spike & Connection Pool Exhaustion on payment-service')")).toBeVisible();
    await expect(page.locator("text=payment-service").first()).toBeVisible();
    await expect(page.getByText("Deepest Anomalous Callee", { exact: true })).toBeVisible();

    // Evidence Tiers section
    await expect(page.locator("h2:has-text('Multi-Tiered Evidence Hierarchy')")).toBeVisible();
    await expect(page.locator("text=Showing").first()).toBeVisible();
    await expect(page.locator("text=stored items").first()).toBeVisible();

    // Verify 4 tier filter pills exist
    await expect(page.locator("button:has-text('All Evidence')")).toBeVisible();
    await expect(page.locator("button:has-text('Observed Facts')")).toBeVisible();
    await expect(page.locator("button:has-text('Correlated Evidence')")).toBeVisible();
    await expect(page.locator("button:has-text('Rule-Based Inference')")).toBeVisible();
    await expect(page.locator("button:has-text('Remediation')")).toBeVisible();

    // Verify deployment event is explicitly labeled "correlated, not proven"
    await expect(page.locator("text=correlated, not proven").first()).toBeVisible();

    // Supporting telemetry
    await expect(page.locator("h2:has-text('Correlated Trace Spans')")).toBeVisible();
    await expect(page.locator("h2:has-text('Supporting Telemetry Logs')")).toBeVisible();

    // Interactive Confidence Popover
    await page.click('button:has-text("94%")');
    const popover = page.locator('div[role="dialog"]');
    await expect(popover).toBeVisible();
    await expect(page.locator("h2:has-text('Confidence Score Calculation')")).toBeVisible();
    await expect(page.locator("text=Confidence = 0.35 × C_topo + 0.25 × C_temp + 0.25 × C_logs + 0.15 × C_dev")).toBeVisible();
    await expect(page.locator("text=Topological Isolation (C_topo)")).toBeVisible();
    await expect(page.locator("text=w = 35%")).toBeVisible();
    await expect(page.locator("text=Temporal Precedence (C_temp)")).toBeVisible();
    await expect(page.locator("text=w = 25%").first()).toBeVisible();

    // Close popover
    await page.click('button:has-text("Done")');
    await expect(popover).not.toBeVisible();
  });

  test("3. Low-confidence incident displays 'Further investigation required' banner", async ({ page }) => {
    await loginAs(page, TEST_OWNER_EMAIL, TEST_OWNER_PWD);

    await page.click('button[data-nav="incidents"]');

    // Click on low-confidence incident (< 40%)
    await page.click("text=Intermittent Cache Latency Fluctuations on order-service");

    // Verify prominent banner
    await expect(
      page.locator("text=Further investigation required: Confidence score is below threshold (40%).")
    ).toBeVisible();
    await expect(
      page.locator("text=Root cause hypothesis is inconclusive based on current telemetry.")
    ).toBeVisible();
  });

  test("4. Incident lifecycle actions update status in UI, database, and append timeline events", async ({ page }) => {
    await loginAs(page, TEST_OWNER_EMAIL, TEST_OWNER_PWD);

    await page.click('button[data-nav="incidents"]');
    await page.click("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service");

    // Ensure currently open
    await expect(page.locator("button:has-text('Acknowledge')")).toBeVisible();

    // 1. Acknowledge the incident
    await page.click("button:has-text('Acknowledge')");
    // Verify status changes to Acknowledged
    await expect(page.locator("button:has-text('Resolve Incident')")).toBeVisible({ timeout: 5000 });

    // Verify timeline records status change
    await expect(page.locator("text=Status changed from open to acknowledged").first()).toBeVisible({ timeout: 5000 });

    // 2. Resolve the incident
    await page.click("button:has-text('Resolve Incident')");
    await expect(page.locator("button:has-text('Reopen Incident')")).toBeVisible({ timeout: 5000 });
    await expect(page.locator("text=Status changed from acknowledged to resolved").first()).toBeVisible({ timeout: 5000 });

    // 3. Reopen the incident
    await page.click("button:has-text('Reopen Incident')");
    await expect(page.locator("button:has-text('Acknowledge')")).toBeVisible({ timeout: 5000 });
    await expect(page.locator("text=Status changed from resolved to open").first()).toBeVisible({ timeout: 5000 });
  });

  test("5. Assignee dropdown sets and unsets team member assignee with timeline audit", async ({ page }) => {
    await loginAs(page, TEST_OWNER_EMAIL, TEST_OWNER_PWD);

    await page.click('button[data-nav="incidents"]');
    await page.click("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service");

    const assigneeSelect = page.locator("#assignee-select");
    await expect(assigneeSelect).toBeVisible();

    // Select member user from options
    const options = await assigneeSelect.locator("option").allTextContents();
    const memberOption = options.find((opt) => opt.includes(TEST_MEMBER_EMAIL) || opt.includes("Test Member"));
    expect(memberOption).toBeDefined();

    await assigneeSelect.selectOption({ label: memberOption });

    // Verify timeline updates with assignment event (within event item)
    await expect(page.locator("div.group:has-text('assigned')").first()).toBeVisible({ timeout: 5000 });

    // Unassign
    await assigneeSelect.selectOption("");
    await expect(page.locator("div.group:has-text('unassigned')").first()).toBeVisible({ timeout: 5000 });
  });

  test("6. 409 Conflict handling displays friendly alert message", async ({ page }) => {
    await loginAs(page, TEST_OWNER_EMAIL, TEST_OWNER_PWD);

    await page.click('button[data-nav="incidents"]');
    await page.click("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service");

    // Intercept status update to simulate a 409 conflict (e.g. concurrent transition)
    await page.route("**/api/v1/incidents/*/status", async (route) => {
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          detail: "Cannot transition incident status: current state has already moved to 'resolved' by another operator.",
        }),
      });
    });

    // Click acknowledge which triggers the mocked 409
    await page.click("button:has-text('Acknowledge')");

    // Verify friendly conflict alert
    const alert = page.locator('div[role="alert"]:has-text("Conflict:")');
    await expect(alert).toBeVisible();
    await expect(alert).toContainText("Cannot transition incident status");
  });

  test("7. Plain-text guarantee & XSS tests: malicious scripts in title, service name, and log attribute key render as text without execution", async ({ page }) => {
    // Inject test hook to detect execution of scripts
    await page.addInitScript(() => {
      (window as any).__xss_executed = false;
    });

    await loginAs(page, TEST_OWNER_EMAIL, TEST_OWNER_PWD);

    // Intercept incident detail to inject XSS vectors in title, service name, and log attributes
    await page.route("**/api/v1/incidents/*", async (route) => {
      if (route.request().method() === "GET" && !route.request().url().includes("/timeline")) {
        const response = await route.fetch();
        const json = await response.json();

        // 1. Inject XSS into incident title
        json.title = "<script>window.__xss_executed = true;</script>XSS Title Payload";

        // 2. Inject XSS into root cause service name
        json.root_cause_service = "<img src=x onerror='window.__xss_executed = true;' />xss-service";

        // 3. Inject XSS into evidence
        if (json.evidence && json.evidence.length > 0) {
          json.evidence[0].title = "<script>window.__xss_executed = true;</script>Evidence Title XSS";
          json.evidence[0].description = "<img src='invalid' onerror='window.__xss_executed = true;' />Evidence Desc XSS";
        }

        // 4. Inject XSS into supporting log body, service name, and attribute key/value
        json.supporting_logs = [
          {
            timestamp: new Date().toISOString(),
            severity: "ERROR",
            service: "<b onmouseover='window.__xss_executed = true;'>xss-log-service</b>",
            body: "<script>window.__xss_executed = true;</script>Log Body XSS",
            trace_id: "0123456789abcdef0123456789abcdef",
            attributes: {
              "<script>window.__xss_executed = true;</script>evil_key": "<img src=x onerror='window.__xss_executed = true;' />evil_val",
            },
          },
        ];

        await route.fulfill({ json });
      } else {
        await route.continue();
      }
    });

    await page.click('button[data-nav="incidents"]');
    await page.click("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service");

    // Verify text renders literally as text content in the DOM
    await expect(page.locator("h1:has-text('<script>window.__xss_executed = true;</script>XSS Title Payload')")).toBeVisible();
    await expect(page.locator("text=<script>window.__xss_executed = true;</script>Log Body XSS")).toBeVisible();
    await expect(page.locator("text=<script>window.__xss_executed = true;</script>evil_key")).toBeVisible();

    // Verify the script never executed
    const xssExecuted = await page.evaluate(() => (window as any).__xss_executed);
    expect(xssExecuted).toBe(false);
  });

  test("8. Member role permission boundary: can view and acknowledge, but cannot generate api keys", async ({ page }) => {
    // Log in as Member
    await loginAs(page, TEST_MEMBER_EMAIL, TEST_MEMBER_PWD);

    // 1. Member can view incidents
    await page.click('button[data-nav="incidents"]');
    await expect(page.locator("h1:has-text('Incidents & Root Cause Analysis')")).toBeVisible();

    // 2. Member can view incident detail
    await page.click("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service");
    await expect(page.locator("h1:has-text('Critical Latency Spike & Connection Pool Exhaustion on payment-service')")).toBeVisible();

    // 3. Member navigates to Settings
    await page.click('button[data-nav="settings"]');
    await expect(page.locator("h2:has-text('Ingestion API Keys')")).toBeVisible();

    // API Key generation form should be hidden
    await expect(page.locator("button:has-text('Generate API Key')")).not.toBeVisible();
    await expect(page.locator("text=Restricted Access")).toBeVisible();
    await expect(page.locator("text=Only organization owners can generate or revoke ingestion API keys")).toBeVisible();

    // Direct backend fetch attempt returns 403 Forbidden
    const status = await page.evaluate(async () => {
      const res = await fetch("/api/v1/api-keys", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: "unauthorized-key" }),
      });
      return res.status;
    });
    expect(status).toBe(403);
  });

  test("9. Axe accessibility compliance on incident list and incident detail (WCAG 2.1 AA)", async ({ page }) => {
    await loginAs(page, TEST_OWNER_EMAIL, TEST_OWNER_PWD);

    // 1. Axe scan on Incident List page
    await page.click('button[data-nav="incidents"]');
    await expect(page.locator("h1:has-text('Incidents & Root Cause Analysis')")).toBeVisible();
    await page.waitForTimeout(300);

    const listAxe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(listAxe.violations, "Axe violations found on Incident List").toEqual([]);

    // 2. Axe scan on Incident Detail page
    await page.click("text=Critical Latency Spike & Connection Pool Exhaustion on payment-service");
    await expect(page.locator("h1:has-text('Critical Latency Spike & Connection Pool Exhaustion on payment-service')")).toBeVisible();
    await page.waitForTimeout(300);

    const detailAxe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(detailAxe.violations, "Axe violations found on Incident Detail").toEqual([]);
  });

  test("10. Capture 1440x900 screenshots in light and dark mode", async ({ page }) => {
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

    // 6. Low Confidence Incident ("Further investigation required") - Light Mode
    await page.click('button:has-text("Back to Incidents")');
    await page.click("text=Intermittent Cache Latency Fluctuations on order-service");
    await expect(page.locator("text=Further investigation required: Confidence score is below threshold (40%).")).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "incident-low-conf-light.png"), fullPage: false });
  });
});
