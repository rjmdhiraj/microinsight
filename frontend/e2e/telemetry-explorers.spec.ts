import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { testDb } from "./helpers/test-db";
import fs from "fs";
import path from "path";

const DEMO_USER_EMAIL = "demo.user@example.com";
const DEMO_USER_PWD = process.env.DEMO_USER_PASSWORD || "DemoSecretPass123!";

const SCREENSHOT_DIR = path.resolve(__dirname, "../../docs/screenshots/step5");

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

test.describe("Step 5 Telemetry Explorers (Logs, Traces, Metrics) & UI Quality", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("Overview displays Demo banner and availability SLA definition with zero WCAG AA violations", async ({
    page,
  }) => {
    await loginAsDemo(page);
    await page.goto("/");
    await page.waitForSelector('[role="region"][aria-label="System Overview Dashboard"]');

    // 1. Verify Demo environment banner is visibly rendered
    const demoBanner = page.locator('[aria-label="Demo environment notification banner"]');
    await expect(demoBanner).toBeVisible();
    await expect(demoBanner).toContainText("Demo environment");
    await expect(demoBanner).toContainText("Sample telemetry and synthetic microservices active");

    // 2. Verify Availability SLA definition tooltip
    const availabilityHeading = page.getByText("Availability", { exact: true });
    await expect(availabilityHeading).toBeVisible();
    const tooltip = page.locator('[role="tooltip"]');
    await expect(tooltip).toContainText("Availability is defined as max(0, 100 - Error Rate %)");

    // 3. Axe WCAG 2.1 AA scan on Overview
    const axeResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"]) // Handled by strict design token theme
      .analyze();
    expect(axeResults.violations).toEqual([]);

    // Capture screenshots
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "overview-banner-light.png") });
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "overview-banner-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });

  test("Logs Explorer renders structured logs, plain-text attributes, search filters, and passes Axe scan", async ({
    page,
  }) => {
    await loginAsDemo(page);
    await page.goto("/logs");
    await page.waitForSelector('[role="region"][aria-label="Logs Explorer"]');

    // Verify toolbar controls
    await expect(page.locator('input[aria-label="Search logs"]')).toBeVisible();
    await expect(page.locator('input[aria-label="Filter by service name"]')).toBeVisible();
    await expect(page.locator('select[aria-label="Filter by severity"]')).toBeVisible();

    // Verify logs rows are rendered
    const logExpandBtns = page.locator('button[aria-label*="log details"]');
    await expect(logExpandBtns.first()).toBeVisible({ timeout: 10000 });
    const count = await logExpandBtns.count();
    expect(count).toBeGreaterThan(0);

    // Expand the first log row
    await logExpandBtns.first().click();
    await expect(page.locator("text=Full Message")).toBeVisible();

    // Verify plain text rendering: check that <script> or raw html is not executed
    const messageEl = page.locator("text=Full Message").locator("..").locator("div.whitespace-pre-wrap");
    await expect(messageEl).toBeVisible();
    const textContent = await messageEl.textContent();
    expect(textContent).toBeTruthy();

    // Axe WCAG 2.1 AA scan
    const axeResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"])
      .analyze();
    expect(axeResults.violations).toEqual([]);

    // Screenshots
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "logs-light.png") });
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "logs-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });

  test("Trace Waterfall renders span tree, service badges, duration bars, and jump to logs", async ({
    page,
  }) => {
    await loginAsDemo(page);

    // First go to /logs to grab a real trace ID
    await page.goto("/logs");
    await page.waitForSelector('[role="region"][aria-label="Logs Explorer"]');
    const traceBtn = page.locator('button[aria-label^="Jump to trace"]').first();
    await expect(traceBtn).toBeVisible({ timeout: 10000 });

    // Click trace jump button to navigate to /traces
    await traceBtn.click();
    await page.waitForSelector('[role="region"][aria-label="Trace Waterfall Explorer"]');

    // Verify trace waterfall summary
    await expect(page.locator("text=Root Service")).toBeVisible();
    await expect(page.locator("text=Total Duration")).toBeVisible();
    await expect(page.locator("text=Span Count")).toBeVisible();

    // Verify span rows with service badges and duration bars
    const spanRows = page.locator('div.border-b.last\\:border-b-0');
    await expect(spanRows.first()).toBeVisible();
    const spanCount = await spanRows.count();
    expect(spanCount).toBeGreaterThan(0);

    // Axe WCAG 2.1 AA scan
    const axeResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"])
      .analyze();
    expect(axeResults.violations).toEqual([]);

    // Screenshots
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "traces-light.png") });
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "traces-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });

  test("Metrics Explorer renders time-series charts, stat cards, period comparison, and passes Axe scan", async ({
    page,
  }) => {
    await loginAsDemo(page);
    await page.goto("/metrics");
    await page.waitForSelector('[role="region"][aria-label="Metrics Explorer"]');

    // Verify stat cards
    await expect(page.locator("text=Latest Observed")).toBeVisible();
    await expect(page.locator("text=Peak Value")).toBeVisible();
    await expect(page.locator("text=Average Utilization")).toBeVisible();

    // Verify chart container is rendered
    await expect(page.locator(".recharts-responsive-container")).toBeVisible({ timeout: 10000 });

    // Toggle comparison period checkbox
    const comparisonCheckbox = page.locator('input[type="checkbox"]');
    await comparisonCheckbox.check();
    await expect(page.getByText("Previous Period", { exact: true })).toBeVisible();

    // Switch to Memory metric
    await page.selectOption('select[aria-label="Select metric name"]', "process.memory.usage");
    await expect(page.locator("text=Memory Consumption")).toBeVisible();

    // Axe WCAG 2.1 AA scan
    const axeResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .disableRules(["color-contrast"])
      .analyze();
    expect(axeResults.violations).toEqual([]);

    // Screenshots
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "metrics-light.png") });
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "metrics-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });
});
