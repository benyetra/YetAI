import { test, expect, type Page } from '@playwright/test';
import { mkdirSync } from 'fs';
import { collectErrors, fixtures, mockStreaks } from './fixtures/streak-mock';

// Not in test:ci. Run: STREAK_SCREENS=1 npx playwright test tests/streak-finder.screens.spec.ts --project=chromium
const OUT = '/Users/byetz/Development/YetAI/YetAI/.factory/streak-ui/artifacts/screens';
const URL = '/predictions/nba/streaks';
const SIZES = [
  { w: 1440, h: 900, mobile: false },
  { w: 390, h: 844, mobile: true },
] as const;

test.skip(!process.env.STREAK_SCREENS, 'set STREAK_SCREENS=1 to capture screenshots');

async function settle(page: Page) {
  await page.addStyleTag({ content: '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important} nextjs-portal{display:none!important}' });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForFunction(() => Array.from(document.images).every((i) => i.complete));
  await page.waitForTimeout(600);
}

async function noOverflow(page: Page, label: string) {
  const o = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
  expect(o.sw, `${label} horizontal overflow`).toBeLessThanOrEqual(o.iw);
}

for (const s of SIZES) {
  test.describe(`${s.w}`, () => {
    test.use({ viewport: { width: s.w, height: s.h }, isMobile: s.mobile, hasTouch: s.mobile, deviceScaleFactor: 2 });
    mkdirSync(OUT, { recursive: true });

    const shoot = async (page: Page, state: string, opts: { fullPage?: boolean; suffix?: string } = {}) => {
      await settle(page);
      await noOverflow(page, state);
      await page.screenshot({ path: `${OUT}/${state}${opts.suffix ?? ''}-${s.w}.png`, fullPage: opts.fullPage ?? false });
    };

    async function go(page: Page, path: string, mode: Parameters<typeof mockStreaks>[1] = {}) {
      const errors = collectErrors(page);
      await mockStreaks(page, mode);
      await page.goto(path);
      return errors;
    }

    test('board-qualified', async ({ page }) => {
      const errors = await go(page, URL);
      await expect(page.getByTestId('streak-row').first()).toBeVisible();
      await shoot(page, 'board-qualified');
      await shoot(page, 'board-qualified', { fullPage: true, suffix: '-full' });
      expect(errors).toEqual([]);
    });

    test('board-nearmiss', async ({ page }) => {
      await go(page, `${URL}?tab=near_miss`);
      await expect(page.getByText(/Near miss:/).first()).toBeVisible();
      await shoot(page, 'board-nearmiss');
    });

    test('card', async ({ page }) => {
      const errors = await go(page, `${URL}?pick=101`);
      const dialog = page.getByRole('dialog');
      await expect(dialog.getByTestId('streak-ladder')).toBeVisible();
      await expect(dialog.getByTestId('streak-matchup')).toBeVisible();
      await shoot(page, 'card');
      if (s.mobile) {
        const panel = page.getByTestId('streak-card-panel');
        await panel.evaluate((el) => { el.scrollTop = (document.querySelector('[data-testid="streak-ladder"]') as HTMLElement).offsetTop - 60; });
        await shoot(page, 'card', { suffix: '-scrolled' });
        await panel.evaluate((el) => { el.scrollTop = el.scrollHeight; });
        await shoot(page, 'card', { suffix: '-bottom' });
      } else {
        await shoot(page, 'card', { fullPage: true, suffix: '-full' });
      }
      expect(errors).toEqual([]);
    });

    test('empty', async ({ page }) => {
      await go(page, URL, { board: fixtures.streakEmptyBoardFixture });
      await expect(page.getByText('No props qualified or came close today')).toBeVisible();
      await shoot(page, 'empty');
    });

    test('paywall', async ({ page }) => {
      await go(page, URL, { boardStatus: 403, boardBody: { detail: 'premium_required' } });
      await expect(page.getByText(/upgrade|premium|subscribe/i).first()).toBeVisible();
      await shoot(page, 'paywall');
    });

    test('disabled', async ({ page }) => {
      await go(page, URL, { boardStatus: 404, boardBody: { detail: 'streak_finder_disabled' } });
      await expect(page.getByText("Streak Finder isn't switched on yet")).toBeVisible();
      await shoot(page, 'disabled');
    });

    test('past-date', async ({ page }) => {
      await go(page, `${URL}?date=2026-11-29`);
      await expect(page.getByTestId('streak-row').first()).toBeVisible();
      await shoot(page, 'past-date');
    });
  });
}
