import { test, expect, type Page } from '@playwright/test';
import { mkdirSync } from 'fs';
import { mockRealNfl } from './fixtures/nfl-streak-real';

// Not in test:ci. Run: NFL_E2E_SCREENS=1 npx playwright test tests/nfl-streak-finder.r3.screens.spec.ts --project=chromium
const OUT = '/Users/byetz/Development/YetAI/YetAI/.factory/nfl-streak-ui/artifacts/screens';
const URL = '/predictions/nfl/streaks';
test.skip(!process.env.NFL_E2E_SCREENS, 'set NFL_E2E_SCREENS=1 to capture screenshots');

async function settle(page: Page) {
  await page.addStyleTag({ content: '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important} nextjs-portal{display:none!important}' });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(600);
}

for (const s of [{ w: 1440, h: 900 }, { w: 390, h: 844 }]) {
  test.describe(`r3 ${s.w}`, () => {
    test.use({ viewport: { width: s.w, height: s.h }, deviceScaleFactor: 2 });
    const rows = (page: Page) => page.getByTestId('streak-row');
    const shot = async (page: Page, name: string, full = false) => {
      mkdirSync(OUT, { recursive: true });
      await settle(page);
      const o = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
      expect(o.sw, `${name} horizontal overflow`).toBeLessThanOrEqual(o.iw);
      await page.screenshot({ path: `${OUT}/${name}-${s.w}.png`, fullPage: full });
    };
    const go = async (page: Page, path: string) => { await mockRealNfl(page); await page.goto(path); };

    test('boards', async ({ page }) => {
      await go(page, URL);
      await expect(rows(page).first()).toBeVisible();
      await shot(page, 'r3-default-week');
      await page.getByRole('tab', { name: /^Qualified/ }).click();
      await expect(page.getByText('No props cleared the bar this week')).toBeVisible();
      await shot(page, 'r3-qualified-empty');
      await page.getByRole('tab', { name: /All props/ }).click();
      await page.getByLabel('Search any player').fill('Zzyzx');
      await expect(page.getByRole('button', { name: 'Clear search' })).toBeVisible();
      await shot(page, 'r3-search-no-match');
    });

    test('past week', async ({ page }) => {
      await go(page, `${URL}?season=2026&week=12&tab=qualified`);
      await expect(page.getByText('No props cleared the bar that week')).toBeVisible();
      await shot(page, 'r3-past-week');
      await page.getByRole('tab', { name: /All props/ }).click();
      await expect(page.getByTestId('streak-past-all-note')).toBeVisible();
      await expect(rows(page).first()).toBeVisible();
      await shot(page, 'r3-past-week-all');
    });

    test('cards', async ({ page }) => {
      await go(page, `${URL}?pick=3604&tab=all`);
      await expect(page.getByTestId('streak-ladder')).toBeVisible();
      await shot(page, 'r3-card-td');
      await page.getByTestId('streak-card-panel').evaluate((el) => { el.scrollTop = el.scrollHeight; });
      await shot(page, 'r3-card-td-bottom');
      await go(page, `${URL}?season=2026&week=11&tab=qualified&pick=498`);
      await expect(page.getByTestId('streak-season')).toBeVisible();
      await page.getByTestId('streak-card-panel').evaluate((el) => { el.scrollTop = 520; });
      await shot(page, 'r3-card-neutral');
    });
  });
}
