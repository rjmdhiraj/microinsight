import { chromium } from '@playwright/test';
import fs from 'fs';
import path from 'path';

async function main() {
  const outputDir = path.resolve('docs/screenshots');
  if (!fs.existsSync(outputDir)) {
    fs.mkdirSync(outputDir, { recursive: true });
  }

  const browser = await chromium.launch({
    headless: true,
  });

  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    colorScheme: 'dark',
  });

  const page = await context.newPage();
  console.log('Navigating to http://localhost:3000/incidents/inc-2026-001...');
  await page.goto('http://localhost:3000/incidents/inc-2026-001', { waitUntil: 'networkidle' });

  // 1. Dark Mode Incident/RCA Screenshot (Top: Header + Topology Graph)
  const darkRcaPath = path.join(outputDir, 'incident-rca-dark.png');
  await page.screenshot({ path: darkRcaPath, fullPage: false });
  console.log('Saved Dark Mode Incident/RCA screenshot:', darkRcaPath);

  // 1b. Dark Mode Scrolled View: Evidence Tiers
  await page.evaluate(() => {
    const main = document.querySelector('main');
    if (main) main.scrollTop = 580;
  });
  await page.waitForTimeout(400);
  const darkEvidencePath = path.join(outputDir, 'incident-rca-dark-evidence.png');
  await page.screenshot({ path: darkEvidencePath, fullPage: false });
  console.log('Saved Dark Mode Evidence screenshot:', darkEvidencePath);

  // 1c. Dark Mode Timeline & Supporting Telemetry
  await page.evaluate(() => {
    const main = document.querySelector('main');
    if (main) main.scrollTop = 1300;
  });
  await page.waitForTimeout(400);
  const darkTimelinePath = path.join(outputDir, 'incident-rca-dark-timeline-logs.png');
  await page.screenshot({ path: darkTimelinePath, fullPage: false });
  console.log('Saved Dark Mode Timeline & Logs screenshot:', darkTimelinePath);

  // Scroll back to top for popover
  await page.evaluate(() => {
    const main = document.querySelector('main');
    if (main) main.scrollTop = 0;
  });
  await page.waitForTimeout(300);

  // 2. Open Confidence Score Popover ("How this was calculated")
  const confidenceBtn = page.locator('button:has-text("High Confidence")');
  if (await confidenceBtn.count() > 0) {
    await confidenceBtn.first().click();
    await page.waitForSelector('text=Confidence Score Calculation', { timeout: 3000 });
    await page.waitForTimeout(400);
    const popoverPath = path.join(outputDir, 'incident-confidence-popover.png');
    await page.screenshot({ path: popoverPath, fullPage: false });
    console.log('Saved Confidence Popover screenshot:', popoverPath);

    // Close popover
    const closeBtn = page.locator('button:has-text("Got it")');
    if (await closeBtn.count() > 0) {
      await closeBtn.first().click();
    } else {
      await page.keyboard.press('Escape');
    }
    await page.waitForTimeout(300);
  }

  // 3. Switch to Light Mode by clicking the theme toggle button
  const toggleBtn = page.locator('button[aria-label*="theme"]');
  if (await toggleBtn.count() > 0) {
    await toggleBtn.click();
    await page.waitForTimeout(400);
  }

  const lightRcaPath = path.join(outputDir, 'incident-rca-light.png');
  await page.screenshot({ path: lightRcaPath, fullPage: false });
  console.log('Saved Light Mode Incident/RCA screenshot:', lightRcaPath);

  // 3b. Light Mode Scrolled View: Evidence Tiers, Progression Timeline & Supporting Telemetry
  await page.evaluate(() => {
    const main = document.querySelector('main');
    if (main) main.scrollTop = 580;
  });
  await page.waitForTimeout(400);
  const lightEvidencePath = path.join(outputDir, 'incident-rca-light-evidence.png');
  await page.screenshot({ path: lightEvidencePath, fullPage: false });
  console.log('Saved Light Mode Evidence screenshot:', lightEvidencePath);

  // 3c. Light Mode Timeline & Supporting Telemetry
  await page.evaluate(() => {
    const main = document.querySelector('main');
    if (main) main.scrollTop = 1300;
  });
  await page.waitForTimeout(400);
  const lightTimelinePath = path.join(outputDir, 'incident-rca-light-timeline-logs.png');
  await page.screenshot({ path: lightTimelinePath, fullPage: false });
  console.log('Saved Light Mode Timeline & Logs screenshot:', lightTimelinePath);

  await browser.close();
  console.log('All Step 2 screenshots captured successfully!');
}

main().catch((err) => {
  console.error('Screenshot capture failed:', err);
  process.exit(1);
});
