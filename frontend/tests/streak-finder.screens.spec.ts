import { test, expect, type Page } from '@playwright/test';
import { mkdirSync } from 'fs';
import boardDerived from './fixtures/streak-real/board-today-derived.json';
import boardPast from './fixtures/streak-real/board-past-graded.json';
import boardToday from './fixtures/streak-real/board-today.json';
import push961 from './fixtures/streak-real/card-push-l10-961.json';
import zero835 from './fixtures/streak-real/card-zero-undermin-835.json';
import fallback1088 from './fixtures/streak-real/card-fallback-1088.json';
import low964 from './fixtures/streak-real/card-lowsample-964.json';
import withdrawn1057 from './fixtures/streak-real/card-withdrawn-moved-1057.json';
import pastVoid1227 from './fixtures/streak-real/card-past-void-1227.json';
import { collectErrors, fixtures, mockStreaks } from './fixtures/streak-mock';

// Not in test:ci. Run: STREAK_SCREENS=1 npx playwright test tests/streak-finder.screens.spec.ts --project=chromium
const OUT = '/Users/byetz/Development/YetAI/YetAI/.factory/streak-ui/artifacts/screens';
const OUT3 = '/Users/byetz/Development/YetAI/YetAI/.factory/streak-ui/artifacts/screens-r3';
type J = Record<string, unknown>;
const details = { 961: push961, 835: zero835, 1088: fallback1088, 964: low964, 1057: withdrawn1057, 1227: pastVoid1227 } as unknown as Record<number, J>;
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

    // ---- round 3 (real backend responses) ----
    const shoot3 = async (page: Page, state: string, fullPage = false) => {
      await settle(page);
      await noOverflow(page, state);
      mkdirSync(OUT3, { recursive: true });
      await page.screenshot({ path: `${OUT3}/${state}-${s.w}.png`, fullPage });
    };
    const go3 = (page: Page, path: string, board: J = boardToday as unknown as J) => go(page, path, { board, details });
    const inCard = async (page: Page) => { await expect(page.getByTestId('streak-ladder')).toBeVisible(); await page.waitForTimeout(1500); };
    const panelTo = (page: Page, testId: string) => page.getByTestId('streak-card-panel').evaluate((el, id) => { const t = document.querySelector(`[data-testid="${id}"]`) as HTMLElement; el.scrollTop = t.offsetTop - 70; }, testId);

    test('r3-board-moved-withdrawn', async ({ page }) => {
      await go3(page, URL, boardDerived as unknown as J);
      await expect(page.getByTestId('streak-row-moved').first()).toBeVisible();
      await shoot3(page, 'board-moved-withdrawn', true);
    });
    test('r3-card-push-l10', async ({ page }) => {
      await go3(page, `${URL}?pick=961`);
      await inCard(page);
      await shoot3(page, 'card-push-l10-top');
      await panelTo(page, 'streak-season');
      await shoot3(page, 'card-push-l10-season');
    });
    test('r3-card-zero-undermin', async ({ page }) => {
      await go3(page, `${URL}?pick=835`);
      await inCard(page);
      await panelTo(page, 'streak-season');
      await shoot3(page, 'card-zero-undermin');
    });
    test('r3-card-multiseason', async ({ page }) => {
      await go3(page, `${URL}?pick=961`);
      await inCard(page);
      await page.getByTestId('streak-season-toggle-position').click();
      await page.waitForTimeout(1200);
      await panelTo(page, 'streak-season');
      await shoot3(page, 'card-multiseason');
      await page.getByTestId('streak-season-scroll').evaluate((el) => { el.scrollLeft = 0; });
      await shoot3(page, 'card-multiseason-left');
    });
    test('r3-card-fallback', async ({ page }) => {
      await go3(page, `${URL}?pick=1088`);
      await inCard(page);
      await shoot3(page, 'card-fallback-top');
      await panelTo(page, 'streak-matchup');
      await shoot3(page, 'card-fallback-matchup');
    });
    test('r3-card-lowsample', async ({ page }) => {
      await go3(page, `${URL}?pick=964`);
      await inCard(page);
      await shoot3(page, 'card-lowsample');
    });
    test('r3-chips-near-miss', async ({ page }) => {
      await go3(page, `${URL}?tab=near_miss`);
      await expect(page.getByTestId('streak-row').first()).toBeVisible();
      await shoot3(page, 'board-chips-nearmiss', true);
    });
    test('r3-card-withdrawn', async ({ page }) => {
      await go3(page, `${URL}?pick=1057`);
      await inCard(page);
      await shoot3(page, 'card-withdrawn');
    });
    test('r3-past-void', async ({ page }) => {
      await go3(page, `${URL}?date=2026-11-29`, boardPast as unknown as J);
      await expect(page.getByTestId('streak-row').first()).toBeVisible();
      await shoot3(page, 'past-void', true);
    });
  });
}
