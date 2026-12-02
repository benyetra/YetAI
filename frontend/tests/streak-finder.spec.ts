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

const EDGE = `+${(fixtures.streakPickDetailFixture.pick.edge! * 100).toFixed(1)}%`;
const rows = (page: Page) => page.getByTestId('streak-row');

/** The card must show real content, not an empty shell: header, bars, scorecard, ladder, matchup. */
async function expectFullCard(page: Page) {
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('heading', { name: 'Jayson Tatum' })).toBeVisible();
  await expect(dialog.getByTestId('streak-card-prop')).toHaveText('PTS Over 24.5');
  await expect(dialog.getByText('No price', { exact: true })).toHaveCount(0);
  await expect(dialog.getByText(EDGE)).toBeVisible();
  await expect(dialog.getByTestId('streak-last10')).toContainText('Last 10 · 9 of 10 over 24.5');
  await expect(dialog.getByTestId('streak-last10')).toContainText('Line 24.5');
  // 10 counted L10 games plus the under-10-minute game between them (shown, not counted).
  await expect(dialog.getByTestId('streak-last10').locator('.recharts-bar-rectangle')).toHaveCount(11);
  const score = dialog.getByTestId('streak-scorecard');
  await expect(score).toContainText('9/10');
  await expect(score).toContainText('17/18');
  await expect(dialog.getByTestId('streak-ladder')).toContainText('Line 24.5 (today)');
  await expect(dialog.getByTestId('streak-matchup').locator('tbody tr')).toHaveCount(4);
  await expect(dialog.getByTestId('streak-matchup')).toContainText("Jan 14 '26");
  await expect(dialog.getByTestId('streak-season-toggle-position')).toContainText('vs J. Brunson');
}

test.describe('Streak Finder', () => {
  test('board loads: qualified rows, freshness and record line', async ({ page }) => {
    const { errors } = await open(page);
    await expect(rows(page)).toHaveCount(fixtures.streakBoardFixture.picks.filter((p) => p.tier === 'qualified').length);
    await expect(rows(page).first()).toContainText('Jayson Tatum');
    const rec = page.getByTestId('streak-record');
    await expect(rec).toContainText('Lines as of');
    await expect(rec).toContainText('ET');
    await expect(rec).toContainText('Qualified record · last 30 days');
    await expect(rec).toContainText('30–10–1');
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

  test('searching a player finds a prop below the bar and opens its breakdown', async ({ page }) => {
    const base = fixtures.streakBoardFixture;
    const below = { ...base.picks[0], id: 999, player_name: 'Zed Benchman', tier: 'none', rank: null, near_miss_reason: null, near_miss_detail: null };
    const { errors, urls } = await open(page, URL, { board: { ...base, picks: [...base.picks, below] } });
    await expect(rows(page).first()).toBeVisible();
    await expect(page.getByText('Zed Benchman')).toHaveCount(0);
    await page.getByLabel('Search any player').fill('zed');
    await expect(page).toHaveURL(/tab=all/);
    await expect(page).toHaveURL(/q=zed/);
    await expect(rows(page)).toHaveCount(1);
    await expect(rows(page).first()).toContainText('Zed Benchman');
    expect(urls.some((u) => u.includes('tier=all'))).toBe(true);
    await rows(page).first().getByRole('button', { name: /Open Zed Benchman/ }).click();
    await expect(page.getByRole('dialog').getByTestId('streak-card-tier')).toBeVisible();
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
    await expectFullCard(page);
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(page).not.toHaveURL(/pick=/);
    await expect(page.getByRole('button', { name: /^Open Jayson Tatum/ })).toBeFocused();
    expect(errors).toEqual([]);
  });

  test('?pick deep link opens the card on a cold load', async ({ page }) => {
    const { errors } = await open(page, `${URL}?pick=101`);
    const dialog = page.getByRole('dialog');
    await expect(dialog).toHaveAttribute('aria-modal', 'true'); // the role=dialog root is a zero-size wrapper; the panel is what shows
    await expect(dialog.getByTestId('streak-card-close')).toBeVisible();
    await expect(dialog.getByTestId('streak-last10')).toBeVisible();
    await expect(dialog.getByTestId('streak-scorecard')).toBeVisible();
    await expectFullCard(page);
    expect(errors).toEqual([]);
  });

  test('malformed pick detail shows the card error state, not a fake pick', async ({ page }) => {
    await open(page, `${URL}?pick=101`, { detail: { pick: {}, game_log: [], ladder: [], matchup_games: [] } });
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByTestId('streak-card-error')).toBeVisible();
    await expect(dialog.getByText('Over 0')).toHaveCount(0);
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

  test('filters that match nothing say so and offer Clear filters', async ({ page }) => {
    const { errors } = await open(page, `${URL}?side=under&market=rebounds`);
    await expect(page.getByText('No props match these filters')).toBeVisible();
    await expect(page.getByText('No props cleared the bar today')).toHaveCount(0);
    await page.locator('section').getByRole('button', { name: 'Clear filters' }).click();
    await expect(rows(page).first()).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('edge filter and sort reorder and trim the rows, and live in the URL', async ({ page }) => {
    const { errors } = await open(page, `${URL}?tab=all`);
    await expect(rows(page).first()).toBeVisible();
    const edges = async () => (await rows(page).locator('.sb-edge-val').allTextContents())
      .map((t) => Number(t.replace(/[^\d.+-]/g, '')));
    await page.getByLabel('Sort by').selectOption('edge');
    await expect(page).toHaveURL(/sort=edge/);
    const sorted = await edges();
    expect(sorted.length).toBeGreaterThan(1);
    expect(sorted).toEqual([...sorted].sort((a, b) => b - a));
    await page.getByLabel('Minimum edge').selectOption('20');
    await expect(page).toHaveURL(/min_edge=20/);
    const kept = await edges();
    expect(kept.length).toBeLessThanOrEqual(sorted.length);
    for (const e of kept) expect(e).toBeGreaterThanOrEqual(20);
    // Clear filters drops the edge bar but keeps the chosen sort.
    await page.getByRole('button', { name: 'Clear filters' }).first().click();
    await expect(page).not.toHaveURL(/min_edge/);
    await expect(page).toHaveURL(/sort=edge/);
    expect(errors).toEqual([]);
  });

  test('row shows edge in points, tone chips and a capitalised best book', async ({ page }) => {
    await open(page);
    const first = rows(page).first();
    await expect(first).toContainText(EDGE);
    // blocked CDN image -> PlayerHeadshot onError -> initials, never a broken/flat disc
    await expect(first.getByRole('img', { name: 'Jayson Tatum' })).toHaveText('JT');
    await expect(first.locator('.sb-chip.t-pass').first()).toBeVisible();
    await expect(rows(page).filter({ hasText: 'Tyrese Maxey' }).first()).toContainText('Caesars');
    await page.getByRole('tab', { name: /Near Miss/ }).click();
    await expect(page.locator('.sb-chip.t-near').first()).toBeVisible();
  });

  test('chips show their sample and a hover title; one tab stop per row', async ({ page }) => {
    await open(page);
    const chip = rows(page).first().locator('.sb-chip').first();
    await expect(chip).toContainText('9/10');
    await expect(chip).toHaveAttribute('title', /9\/10 games/);
    // the row-wide hit target must not sit over the chip (hover titles work)
    const box = (await chip.boundingBox())!;
    const topIsChip = await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.closest('.sb-chip'), [box.x + box.width / 2, box.y + box.height / 2]);
    expect(topIsChip).toBe(true);
    await expect(rows(page).first().locator('[tabindex="0"]')).toHaveCount(0);
  });

  test('clicking a chip opens the card; Back closes it', async ({ page }) => {
    await open(page);
    await rows(page).first().locator('.sb-chip').first().click();
    await expect(page.getByRole('dialog').getByTestId('streak-last10')).toBeVisible();
    await page.goBack();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page).not.toHaveURL(/pick=/);
  });

  test('card readout updates on hover', async ({ page }) => {
    await open(page, `${URL}?pick=101`);
    const l10 = page.getByRole('dialog').getByTestId('streak-last10');
    await expect(l10.locator('.recharts-bar-rectangle')).toHaveCount(11);
    const bar = l10.locator('.recharts-bar-rectangle').nth(3);
    await bar.hover();
    await expect(l10.getByTestId('streak-last10-readout')).toContainText(/—/);
    await expect(l10.getByTestId('streak-last10-readout')).not.toContainText('Hover, tap');
  });

  test('missing record falls back to the record endpoint', async ({ page }) => {
    const board = { ...fixtures.streakBoardFixture } as Record<string, unknown>;
    delete board.record;
    await open(page, URL, { board });
    await expect(page.getByTestId('streak-record')).toContainText('30–10–1');
  });

  test('empty board explains itself and keeps Near Miss reachable', async ({ page }) => {
    // R3: with no `tab` an empty board falls back to All props; an explicit tab=qualified keeps the empty state.
    const { errors } = await open(page, `${URL}?tab=qualified`, { board: fixtures.streakEmptyBoardFixture });
    await expect(page.getByText('No props cleared the bar today')).toBeVisible();
    await expect(page.getByText(/Near Miss tab/)).toHaveCount(0);
    await page.getByRole('tab', { name: /Near Miss/ }).click();
    await expect(page.getByText('No near misses today')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('past date shows graded badges and no Gamble It', async ({ page }) => {
    const { errors } = await open(page, `${URL}?date=2026-11-29`);
    await expect(rows(page).first()).toBeVisible();
    await expect(page.getByTestId('streak-freshness')).toContainText('Graded results · Sun Nov 29');
    await expect(page.getByTestId('streak-record')).toContainText('Qualified record · last 30 days');
    await expect(page.getByText(/^(Hit|Miss|Push)/).first()).toBeVisible();
    await expect(page.locator('a[title="Build a one-click betslip on Gambly"]')).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test('engine-shaped payload renders (withdrawn last, null matchup player, null ladder rate)', async ({ page }) => {
    const board = engine.board as Record<string, unknown>;
    const card = engine.cards[0] as Record<string, unknown>;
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
