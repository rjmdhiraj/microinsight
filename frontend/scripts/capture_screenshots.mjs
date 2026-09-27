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
  console.log('Navigating to http://localhost:3000...');
  await page.goto('http://localhost:3000', { waitUntil: 'networkidle' });

  // 1. Dark Mode Screenshot
  const darkPath = path.join(outputDir, 'app-shell-dark.png');
  await page.screenshot({ path: darkPath, fullPage: false });
  console.log('Saved Dark Mode screenshot:', darkPath);

  // 2. Open Command Palette (click Quick Nav or search box)
  const quickNavBtn = page.locator('button:has-text("Quick Nav")');
  if (await quickNavBtn.count() > 0) {
    await quickNavBtn.click();
  } else {
    await page.keyboard.press('Meta+k');
  }
  await page.waitForSelector('input[placeholder*="Type a command"]', { timeout: 3000 });
  await page.waitForTimeout(300);
  const cmdPalettePath = path.join(outputDir, 'command-palette.png');
  await page.screenshot({ path: cmdPalettePath, fullPage: false });
  console.log('Saved Command Palette screenshot:', cmdPalettePath);

  // Close Command Palette
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);

  // 3. Switch to Light Mode by clicking the theme toggle button
  // Toggle button has title or aria-label containing "theme"
  const toggleBtn = page.locator('button[aria-label*="theme"]');
  if (await toggleBtn.count() > 0) {
    await toggleBtn.click();
    await page.waitForTimeout(400);
  }

  const lightPath = path.join(outputDir, 'app-shell-light.png');
  await page.screenshot({ path: lightPath, fullPage: false });
  console.log('Saved Light Mode screenshot:', lightPath);

  await browser.close();
  console.log('All screenshots captured successfully!');
}

main().catch((err) => {
  console.error('Screenshot capture failed:', err);
  process.exit(1);
});
