import { test, expect, type Page } from '@playwright/test';
import engine from './fixtures/streak-engine-api.json';
import { collectErrors, fixtures, mockStreaks } from './fixtures/streak-mock';

const URL = '/predictions/nba/streaks';

async function open(page: Page, path = URL, mode: Parameters<typeof mockStreaks>[1] = {}) {
  const errors = collectErrors(page);
  const urls = await mockStreaks(page, mode);
  await page.goto(path);
  return { errors, urls };
}

const rows = (page: Page) => page.getByTestId('streak-row');

test.describe('Streak Finder', () => {
  test('board loads: qualified rows, freshness and record line', async ({ page }) => {
    const { errors } = await open(page);
    await expect(rows(page)).toHaveCount(fixtures.streakBoardFixture.picks.filter((p) => p.tier === 'qualified').length);
    await expect(rows(page).first()).toContainText('Jayson Tatum');
    const rec = page.getByTestId('streak-record');
    await expect(rec).toContainText('Lines as of');
    await expect(rec).toContainText('ET');
    await expect(rec).toContainText('Last 30 days');
    await expect(rec).toContainText('hit rate');
    expect(errors).toEqual([]);
  });

  test('Near Miss tab shows the miss detail', async ({ page }) => {
    const { errors } = await open(page);
    await expect(rows(page).first()).toBeVisible();
    await page.getByRole('tab', { name: /Near Miss/ }).click();
    await expect(page.getByRole('tab', { name: /Near Miss/ })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByText(/Near miss:/).first()).toBeVisible();
    expect(await rows(page).count()).toBeGreaterThan(0);
    expect(errors).toEqual([]);
  });

  test('side filter updates the URL and the rows', async ({ page }) => {
    const { errors, urls } = await open(page);
    await expect(rows(page).first()).toBeVisible();
    const before = await rows(page).count();
    await page.getByLabel('Over or under').selectOption('under');
    await expect(page).toHaveURL(/side=under/);
    await expect.poll(() => rows(page).count()).toBeLessThan(before);
    await expect(rows(page).first()).toContainText('Under');
    expect(urls.some((u) => u.includes('side=under'))).toBe(true);
    expect(errors).toEqual([]);
  });

  test('card opens from a row, shows charts, Escape closes', async ({ page }) => {
    const { errors } = await open(page);
    await page.getByRole('button', { name: /^Open Jayson Tatum/ }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toHaveAttribute('aria-modal', 'true'); // the role=dialog root is a zero-size wrapper; the panel is what shows
    await expect(dialog.getByTestId('streak-card-close')).toBeVisible();
    await expect(page).toHaveURL(/pick=101/);
    await expect(dialog.getByTestId('streak-last10')).toBeVisible();
    await expect(dialog.getByTestId('streak-scorecard')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(page).not.toHaveURL(/pick=/);
    expect(errors).toEqual([]);
  });

  test('?pick deep link opens the card on a cold load', async ({ page }) => {
    const { errors } = await open(page, `${URL}?pick=101`);
    const dialog = page.getByRole('dialog');
    await expect(dialog).toHaveAttribute('aria-modal', 'true'); // the role=dialog root is a zero-size wrapper; the panel is what shows
    await expect(dialog.getByTestId('streak-card-close')).toBeVisible();
    await expect(dialog.getByTestId('streak-last10')).toBeVisible();
    await expect(dialog.getByTestId('streak-scorecard')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('403 shows the paywall', async ({ page }) => {
    await open(page, URL, { boardStatus: 403, boardBody: { detail: 'premium_required' } });
    await expect(page.getByText(/upgrade|premium|subscribe/i).first()).toBeVisible();
    await expect(rows(page)).toHaveCount(0);
  });

  test('404 streak_finder_disabled shows the switched-off state', async ({ page }) => {
    const { errors } = await open(page, URL, { boardStatus: 404, boardBody: { detail: 'streak_finder_disabled' } });
    await expect(page.getByText("Streak Finder isn't switched on yet")).toBeVisible();
    expect(errors.filter((e) => !/404/.test(e))).toEqual([]);
  });

  test('empty board explains itself and keeps Near Miss reachable', async ({ page }) => {
    const { errors } = await open(page, URL, { board: fixtures.streakEmptyBoardFixture });
    await expect(page.getByText('No props cleared the bar today')).toBeVisible();
    await page.getByRole('tab', { name: /Near Miss/ }).click();
    await expect(page.getByText('No near misses today')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('past date shows graded badges and no Gamble It', async ({ page }) => {
    const { errors } = await open(page, `${URL}?date=2026-11-29`);
    await expect(rows(page).first()).toBeVisible();
    await expect(page.getByText(/^(Hit|Miss|Push)/).first()).toBeVisible();
    await expect(page.locator('a[title="Build a one-click betslip on Gambly"]')).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test('engine-shaped payload renders (withdrawn last, null matchup player, null ladder rate)', async ({ page }) => {
    const board = engine.board as any;
    const card = engine.cards[0] as any;
    const { errors } = await open(page, `${URL}?tab=near_miss`, { board, detail: card });
    await expect(rows(page).first()).toBeVisible();
    // withdrawn pick (rank null) sorts after live ones and is labelled
    await expect(rows(page).last()).toContainText('Withdrawn');
    await page.getByRole('tab', { name: /Qualified/ }).click();
    await page.getByRole('button', { name: /^Open Jayson Tatum/ }).click();
    await expect(page.getByRole('dialog').getByTestId('streak-ladder')).toBeVisible();
    await expect(page.getByRole('dialog').getByTestId('streak-season')).toBeVisible();
    expect(errors).toEqual([]);
  });
});
