import { test, expect, type Page } from '@playwright/test';
import { mkdirSync } from 'fs';
import { emptyBoard, mockNflStreaks, nfl, withNeutralPick, type NflMode } from './fixtures/nfl-streak-mock';

// Not in test:ci. Run: NFL_E2E_SCREENS=1 npx playwright test tests/nfl-streak-finder.screens.spec.ts --project=chromium
const OUT = '/Users/byetz/Development/YetAI/YetAI/.factory/nfl-streak-ui/artifacts/screens';
const URL = '/predictions/nfl/streaks';
test.skip(!process.env.NFL_E2E_SCREENS, 'set NFL_E2E_SCREENS=1 to capture screenshots');

async function settle(page: Page) {
  await page.addStyleTag({ content: '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important} nextjs-portal{display:none!important}' });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(600);
}
async function noOverflow(page: Page, label: string) {
  const o = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
  expect(o.sw, `${label} horizontal overflow`).toBeLessThanOrEqual(o.iw);
}

for (const s of [{ w: 1440, h: 900 }, { w: 390, h: 844 }]) {
  test.describe(`${s.w}`, () => {
    test.use({ viewport: { width: s.w, height: s.h }, deviceScaleFactor: 2 });
    const go = async (page: Page, path: string, mode: NflMode = {}) => {
      await mockNflStreaks(page, mode);
      await page.goto(path);
    };
    const shot = async (page: Page, name: string, full = false) => {
      mkdirSync(OUT, { recursive: true });
      await settle(page);
      await noOverflow(page, name);
      await page.screenshot({ path: `${OUT}/${name}-${s.w}.png`, fullPage: full });
    };
    const rows = (page: Page) => page.getByTestId('streak-row');
    const scrollPanel = (page: Page, to: number | 'end') =>
      page.getByTestId('streak-card-panel').evaluate((el, t) => { el.scrollTop = t === 'end' ? el.scrollHeight : (t as number); }, to);

    test('boards', async ({ page }) => {
      await go(page, URL);
      await expect(rows(page).first()).toBeVisible();
      await shot(page, 'board-qualified', true);
      await page.getByRole('tab', { name: /Near Miss/ }).click();
      await expect(page.getByText(/Near miss:/).first()).toBeVisible();
      await shot(page, 'board-nearmiss', true);
      await page.getByRole('tab', { name: /All props/ }).click();
      await expect(rows(page)).toHaveCount(nfl.boardAll.picks.length);
      await shot(page, 'board-all', true);
      await page.getByLabel('Search any player').fill('kelce');
      await expect(rows(page)).toHaveCount(1);
      await shot(page, 'search');
      await rows(page).first().getByRole('button', { name: /Open Travis Kelce/ }).click();
      await expect(page.getByTestId('streak-card-tier')).toContainText('Below the bar');
      await shot(page, 'search-below-bar-card');
    });

    test('cards', async ({ page }) => {
      await go(page, URL);
      await rows(page).first().getByRole('button', { name: /Open CeeDee Lamb/ }).click();
      await expect(page.getByTestId('streak-matchup')).toBeVisible();
      await shot(page, 'card-yards-top');
      await scrollPanel(page, 520); await shot(page, 'card-yards-log');
      await scrollPanel(page, 'end'); await shot(page, 'card-yards-vs');
      await page.keyboard.press('Escape');
      await page.goto(`${URL}?tab=near_miss`);
      await rows(page).filter({ hasText: 'Saquon Barkley' }).getByRole('button', { name: /Open/ }).click();
      await expect(page.getByTestId('streak-ladder')).toBeVisible();
      await shot(page, 'card-td-top');
      await scrollPanel(page, 'end'); await shot(page, 'card-td-bottom');
    });

    test('no previous games', async ({ page }) => {
      const id = nfl.board.picks[0].id;
      await go(page, URL, { details: { [id]: { ...nfl.receiving, pick: { ...nfl.receiving.pick, ...nfl.board.picks[0] }, matchup_games: [] } } });
      await rows(page).first().getByRole('button', { name: /Open/ }).click();
      await expect(page.getByTestId('streak-matchup-empty')).toContainText('No previous games against');
      await scrollPanel(page, 'end'); await shot(page, 'card-no-previous-games');
    });

    test('report pending + did not practice', async ({ page }) => {
      const b = JSON.parse(JSON.stringify(nfl.board));
      b.availability = 'report_pending';
      b.picks[0].warnings = ['did_not_practice'];
      await go(page, URL, { board: b });
      await expect(page.getByTestId('streak-availability')).toBeVisible();
      await shot(page, 'board-report-pending');
    });

    test('neutral site', async ({ page }) => {
      await go(page, URL, { board: withNeutralPick(nfl.board) });
      await expect(rows(page).first()).toContainText('DAL vs PHI');
      await shot(page, 'board-neutral');
      await rows(page).first().getByRole('button', { name: /Open/ }).click();
      await expect(page.getByTestId('streak-scorecard')).toBeVisible();
      await shot(page, 'card-neutral');
    });

    test('empty week, past week, paywall, disabled', async ({ page }) => {
      await go(page, URL, { board: emptyBoard(true), weeks: { 13: nfl.board } });
      await expect(page.getByText("Lines for Week 14 aren't posted yet")).toBeVisible();
      await shot(page, 'empty-week');
      await page.goto(`${URL}?season=2026&week=12`);
      await expect(page.getByText(/Graded results · Week 12/)).toBeVisible();
      await shot(page, 'past-week', true);
    });
    test('paywall', async ({ page }) => {
      await go(page, URL, { boardStatus: 403, boardBody: { detail: 'premium_required' } });
      await expect(page.getByText(/NFL props/i)).toBeVisible();
      await shot(page, 'paywall');
    });
    test('disabled', async ({ page }) => {
      await go(page, URL, { boardStatus: 404, boardBody: { detail: 'streak_finder_disabled' } });
      await expect(page.getByText("Streak Finder isn't switched on yet")).toBeVisible();
      await shot(page, 'disabled');
    });
  });
}
