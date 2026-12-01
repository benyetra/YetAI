import { test, expect, type Page } from '@playwright/test';
import { mockRealNfl, real, type RealMode } from './fixtures/nfl-streak-real';
import { collectErrors, emptyBoard, mockNflStreaks, nfl, withNeutralPick, type NflMode } from './fixtures/nfl-streak-mock';

const URL = '/predictions/nfl/streaks';
const rows = (page: Page) => page.getByTestId('streak-row');

async function open(page: Page, path = URL, mode: NflMode = {}) {
  const errors = collectErrors(page);
  const urls = await mockNflStreaks(page, mode);
  await page.goto(path);
  return { errors, urls };
}

const qualified = nfl.board.picks.filter((p: { tier: string }) => p.tier === 'qualified');
const nearMiss = nfl.board.picks.filter((p: { tier: string }) => p.tier === 'near_miss');

test.describe('NFL Streak Finder', () => {
  test('board loads: qualified rows, week picker, record line', async ({ page }) => {
    const { errors } = await open(page);
    await expect(rows(page)).toHaveCount(qualified.length);
    const first = rows(page).first();
    await expect(first).toContainText('CeeDee Lamb');
    await expect(first).toContainText('WR · DAL @ PHI');
    await expect(first).toContainText('Thu 8:15 PM ET');
    await expect(first).toContainText('Rec Yds Over 78.5');
    await expect(page.getByRole('group', { name: 'Week' })).toContainText('Week 13');
    await expect(page.getByRole('group', { name: 'Week' })).toContainText('This week');
    await expect(page.getByTestId('streak-record')).toContainText('Qualified record · last 30 days');
    expect(errors).toEqual([]);
  });

  test('week switch: previous / next update the URL and the board', async ({ page }) => {
    const { errors, urls } = await open(page);
    await expect(rows(page).first()).toBeVisible();
    await page.getByRole('button', { name: 'Previous week' }).click();
    await expect(page).toHaveURL(/season=2026&week=12/);
    await expect(page.getByText(/Graded results · Week 12/)).toBeVisible();
    await expect(page.getByRole('group', { name: 'Week' })).toContainText('Week 12');
    await expect(page.getByRole('group', { name: 'Week' })).not.toContainText('This week');
    expect(urls.some((u) => u.includes('week=12') && !u.includes('date='))).toBe(true);
    await expect(page.getByRole('button', { name: /Gamble/i })).toHaveCount(0);
    await page.getByRole('button', { name: 'Next week' }).click();
    await expect(page).not.toHaveURL(/week=/);
    await expect(rows(page)).toHaveCount(qualified.length);
    expect(errors).toEqual([]);
  });

  test('tab switch: Near Miss shows the miss detail, All props lists every tier', async ({ page }) => {
    const { errors } = await open(page);
    await expect(rows(page).first()).toBeVisible();
    await page.getByRole('tab', { name: /Near Miss/ }).click();
    await expect(page.getByRole('tab', { name: /Near Miss/ })).toHaveAttribute('aria-selected', 'true');
    await expect(rows(page)).toHaveCount(nearMiss.length);
    await expect(page.getByText(/Near miss:/).first()).toBeVisible();
    await page.getByRole('tab', { name: /All props/ }).click();
    await expect(page).toHaveURL(/tab=all/);
    await expect(rows(page)).toHaveCount(nfl.boardAll.picks.length);
    expect(errors).toEqual([]);
  });

  test('search finds a prop below the bar and opens its card', async ({ page }) => {
    const { errors, urls } = await open(page);
    await expect(rows(page).first()).toBeVisible();
    await expect(page.getByText('Travis Kelce')).toHaveCount(0);
    await page.getByLabel('Search any player').fill('kelce');
    await expect(page).toHaveURL(/tab=all/);
    await expect(rows(page)).toHaveCount(1);
    await expect(rows(page).first()).toContainText('Travis Kelce');
    expect(urls.some((u) => u.includes('tier=all'))).toBe(true);
    await rows(page).first().getByRole('button', { name: /Open Travis Kelce/ }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('heading', { name: 'Travis Kelce' })).toBeVisible();
    await expect(dialog.getByTestId('streak-card-tier')).toContainText('Below the bar');
    await expect(dialog.getByTestId('streak-scorecard')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('yardage card: defense line, week axis, games vs opponent', async ({ page }) => {
    const { errors } = await open(page);
    await rows(page).first().getByRole('button', { name: /Open CeeDee Lamb/ }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByTestId('streak-card-prop')).toHaveText('Rec Yds Over 78.5');
    await expect(dialog.getByTestId('streak-card-defense')).toContainText('PHI 27th of 32');
    await expect(dialog.getByTestId('streak-last10')).toContainText('over 78.5');
    await expect(dialog.getByTestId('streak-scorecard')).toContainText('9/10');
    await expect(dialog.getByTestId('streak-matchup')).toContainText('Games vs PHI');
    await expect(dialog.getByTestId('streak-matchup')).not.toContainText('Min');
    await expect(dialog.getByTestId('streak-season-axis-label').first().or(dialog.getByText('W4').first())).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('anytime TD card: TDs scored chart and 1+ / 2+ ladder', async ({ page }) => {
    const { errors } = await open(page, `${URL}?tab=near_miss`);
    await rows(page).filter({ hasText: 'Saquon Barkley' }).getByRole('button', { name: /Open Saquon Barkley/ }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByTestId('streak-card-prop')).toHaveText('Anytime TD');
    await expect(dialog.getByTestId('streak-last10')).toContainText(/scored in \d+ of 10/);
    await expect(dialog.getByTestId('streak-ladder')).toContainText('1+ TD');
    await expect(dialog.getByTestId('streak-ladder')).toContainText('2+ TDs');
    expect(errors).toEqual([]);
  });

  test('report pending line and the did-not-practice warning (unknown codes stay readable)', async ({ page }) => {
    const b = JSON.parse(JSON.stringify(nfl.board));
    b.availability = 'report_pending';
    b.picks[0].warnings = ['did_not_practice'];
    b.picks[1].warnings = ['limited_practice_note'];
    const { errors } = await open(page, URL, { board: b });
    await expect(page.getByTestId('streak-availability')).toHaveText("Injury report for this week isn't out yet");
    await expect(rows(page).first()).toContainText('Did not practice (latest report)');
    await expect(rows(page).nth(1)).toContainText('limited practice note');
    await expect(rows(page).nth(1)).not.toContainText('limited_practice_note');
    expect(errors).toEqual([]);
  });

  test('availability reported or absent shows no report line', async ({ page }) => {
    const b = JSON.parse(JSON.stringify(nfl.board));
    b.availability = 'reported';
    await open(page, URL, { board: b });
    await expect(rows(page).first()).toBeVisible();
    await expect(page.getByTestId('streak-availability')).toHaveCount(0);
  });

  test('neutral-site pick: "vs" matchup and a greyed venue chip', async ({ page }) => {
    const { errors } = await open(page, URL, { board: withNeutralPick(nfl.board) });
    const first = rows(page).first();
    await expect(first).toContainText('DAL vs PHI');
    await expect(first.locator('[title*="neutral site"]')).toHaveCount(1);
    await first.getByRole('button', { name: /Open CeeDee Lamb/ }).click();
    await expect(page.getByRole('dialog').getByTestId('streak-scorecard')).toContainText('neutral site');
    expect(errors).toEqual([]);
  });

  for (const withGames of [false, true]) {
    test(`empty current week (${withGames ? 'games listed' : 'no games'}) offers the previous week`, async ({ page }) => {
      const { errors } = await open(page, URL, { board: emptyBoard(withGames), weeks: { 13: nfl.board } });
      await expect(page.getByText("Lines for Week 14 aren't posted yet")).toBeVisible();
      await page.getByRole('button', { name: 'See Week 13' }).click();
      await expect(page).toHaveURL(/season=2026&week=13/);
      await expect(rows(page).first()).toBeVisible();
      expect(errors).toEqual([]);
    });
  }

  test('403 shows the NFL paywall', async ({ page }) => {
    await open(page, URL, { boardStatus: 403, boardBody: { detail: 'premium_required' } });
    await expect(page.getByText('Streak Finder is a PRO feature', { exact: true })).toBeVisible();
    await expect(page.getByText(/Rules-based NFL props/)).toBeVisible();
    await expect(rows(page)).toHaveCount(0);
  });

  test('404 streak_finder_disabled shows the switched-off state', async ({ page }) => {
    const { errors } = await open(page, URL, { boardStatus: 404, boardBody: { detail: 'streak_finder_disabled' } });
    await expect(page.getByText("Streak Finder isn't switched on yet")).toBeVisible();
    // collectErrors already drops the browser's own "Failed to load resource ... 404" line; nothing else may be logged.
    expect(errors).toEqual([]);
  });

  test('error shows Retry, which reloads the board', async ({ page }) => {
    await open(page, URL, { failBoard: 2 });
    await expect(page.getByRole('button', { name: 'Retry' })).toBeVisible();
    // Dev (StrictMode) fetches twice on mount and a production build once, so the number of failed
    // requests left when Retry is clicked differs: keep retrying until the board loads.
    await expect(async () => {
      const retry = page.getByRole('button', { name: 'Retry' });
      if (await retry.isVisible()) await retry.click();
      await expect(rows(page).first()).toBeVisible({ timeout: 2000 });
    }).toPass();
  });

  test('390 px: no horizontal overflow on the board, All props or the card', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const { errors } = await open(page);
    const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    await expect(rows(page).first()).toBeVisible();
    expect(await overflow()).toBeLessThanOrEqual(0);
    await page.getByRole('tab', { name: /All props/ }).click();
    await expect(rows(page)).toHaveCount(nfl.boardAll.picks.length);
    expect(await overflow()).toBeLessThanOrEqual(0);
    await rows(page).first().getByRole('button', { name: /Open/ }).click();
    await expect(page.getByRole('dialog').getByTestId('streak-scorecard')).toBeVisible();
    expect(await overflow()).toBeLessThanOrEqual(0);
    expect(errors).toEqual([]);
  });
});

// ---- Round 3: real-data checks (tests/fixtures/nfl-streak-real) ----

const openReal = async (page: Page, path = URL, mode: RealMode = {}) => {
  const errors = collectErrors(page);
  const urls = await mockRealNfl(page, mode);
  await page.goto(path);
  return { errors, urls };
};
const AUTO_NOTE = 'No props cleared the 90% bar this week. Showing every prop with a posted line, closest to the bar first.';
const allCount = real.w13All.picks.length;

test.describe('NFL Streak Finder: real lines, empty default', () => {
  test('default week with 0 Qualified and 0 Near Miss shows All props, URL untouched, one line of explanation', async ({ page }) => {
    const { errors, urls } = await openReal(page);
    await expect(rows(page)).toHaveCount(allCount);
    await expect(page.getByTestId('streak-auto-all')).toHaveText(AUTO_NOTE);
    await expect(page.getByRole('tab', { name: /All props/ })).toHaveAttribute('aria-selected', 'true');
    expect(page.url()).not.toContain('?');
    expect(urls.some((u) => u.includes('tier=all'))).toBe(true);
    // The empty qualified board is never drawn: no empty-state title at any point.
    await expect(page.getByText('No props cleared the bar this week')).toHaveCount(0);
    // Lines are posted (lines_as_of present), so the freshness strip never says "not yet posted".
    await expect(page.getByTestId('streak-freshness')).toContainText('Lines as of');
    await expect(page.getByTestId('streak-freshness')).not.toContainText('not yet posted');
    expect(errors).toEqual([]);
  });

  test('picking Qualified is explicit: empty state with "See all N props", which opens All props', async ({ page }) => {
    const { errors } = await openReal(page);
    await expect(rows(page)).toHaveCount(allCount);
    await page.getByRole('tab', { name: /^Qualified/ }).click();
    await expect(page).toHaveURL(/tab=qualified/);
    await expect(page.getByText('No props cleared the bar this week')).toBeVisible();
    await expect(page.getByTestId('streak-auto-all')).toHaveCount(0);
    await page.getByRole('button', { name: `See all ${allCount} props` }).click();
    await expect(page).toHaveURL(/tab=all/);
    await expect(rows(page)).toHaveCount(allCount);
    expect(errors).toEqual([]);
  });

  test('a direct tab=qualified link: empty state, button without a count until All props is known', async ({ page }) => {
    const { errors } = await openReal(page, `${URL}?tab=qualified`);
    await expect(page.getByText('No props cleared the bar this week')).toBeVisible();
    await page.getByRole('button', { name: 'See all props' }).click();
    await expect(rows(page)).toHaveCount(allCount);
    expect(errors).toEqual([]);
  });

  test('search with no match names the query and Clear search clears only q', async ({ page }) => {
    const { errors } = await openReal(page);
    await expect(rows(page)).toHaveCount(allCount);
    await page.getByLabel('Search any player').fill('Zzyzx');
    await expect(page.getByText('No posted line for a player matching "Zzyzx" this week')).toBeVisible();
    await expect(page).toHaveURL(/q=Zzyzx/);
    await page.getByRole('button', { name: 'Clear search' }).click();
    await expect(page).not.toHaveURL(/q=/);
    await expect(page).toHaveURL(/tab=all/);
    await expect(rows(page)).toHaveCount(allCount);
    expect(errors).toEqual([]);
  });

  test('anytime TD card: no "Line 0.5" on either chart, "This week" on the ladder tag', async ({ page }) => {
    const { errors } = await openReal(page, `${URL}?pick=3604&tab=all`);
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByTestId('streak-card-prop')).toHaveText('Anytime TD');
    await expect(dialog.getByTestId('streak-last10')).toBeVisible();
    await expect(dialog.getByTestId('streak-season')).toBeVisible();
    await expect(dialog.getByTestId('streak-last10')).not.toContainText('Line 0.5');
    await expect(dialog.getByTestId('streak-season')).not.toContainText('Line 0.5');
    await expect(dialog.getByTestId('streak-last10')).toContainText('Scored');
    await expect(dialog.getByTestId('streak-ladder-today')).toHaveText('This week');
    expect(errors).toEqual([]);
  });

  test('yardage card keeps its "Line N" legend', async ({ page }) => {
    await openReal(page, `${URL}?pick=3723&tab=all`);
    await expect(page.getByRole('dialog').getByTestId('streak-last10')).toContainText('Line 11.5');
  });
});

test.describe('NFL Streak Finder: real past week', () => {
  const week12 = `${URL}?season=2026&week=12`;
  for (const noGames of [false, true]) {
    test(`Week 12 with nothing published reads as past (${noGames ? 'board without games, reached from the current week' : 'games all kicked off'})`, async ({ page }) => {
      const { errors } = await openReal(page, noGames ? URL : `${week12}&tab=qualified`, { noGames });
      if (noGames) { await expect(rows(page).first()).toBeVisible(); await page.getByRole('button', { name: 'Previous week' }).click(); await expect(page).toHaveURL(/week=12/); await page.getByRole('tab', { name: /^Qualified/ }).click(); await expect(page).toHaveURL(/tab=qualified/); }
      await expect(page.getByTestId('streak-freshness')).toHaveText(/^Graded results · Week 12/);
      await expect(page.getByRole('group', { name: 'Week' })).not.toContainText('This week');
      await expect(page.getByText('No props cleared the bar that week')).toBeVisible();
      await expect(page.getByTestId('streak-record')).not.toContainText(/this week/i);
      await expect(page.getByRole('button', { name: /Gamble/i })).toHaveCount(0);
      expect(errors).toEqual([]);
    });
  }

  test('Week 12 default tab falls back to All props with graded results and the reference note', async ({ page }) => {
    const { errors } = await openReal(page, week12);
    await expect(rows(page)).toHaveCount(real.w12All.picks.length);
    await expect(page.getByTestId('streak-auto-all')).toContainText('No props cleared the 90% bar that week.');
    await expect(page.getByTestId('streak-past-all-note')).toHaveCount(0);
    await page.getByRole('tab', { name: /All props/ }).click();
    await expect(page.getByTestId('streak-past-all-note')).toHaveText('Results for props below the bar are shown for reference; only Qualified and Near Miss picks count toward the record.');
    await expect(rows(page).filter({ hasText: /^.*Hit · \d+/ }).first()).toBeVisible();
    await expect(page.getByRole('button', { name: /Gamble/i })).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test('13/23 shows 57% on the card scorecard and its chip', async ({ page }) => {
    const { errors } = await openReal(page, `${week12}&tab=all&pick=3116`);
    const sc = page.getByRole('dialog').getByTestId('streak-scorecard');
    await expect(sc).toContainText('13/23');
    await expect(sc).toContainText('57%');
    await expect(sc).not.toContainText('56%');
    expect(errors).toEqual([]);
  });

  test('neutral-site card: no Venue pill in the season log', async ({ page }) => {
    const { errors } = await openReal(page, `${URL}?season=2026&week=11&tab=qualified&pick=498`);
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByTestId('streak-season-toggles')).toBeVisible();
    await expect(dialog.getByTestId('streak-season-toggle-all')).toBeVisible();
    await expect(dialog.getByTestId('streak-season-toggle-venue')).toHaveCount(0);
    expect(errors).toEqual([]);
  });
});

test('headshot: initials first, photo fades in over them, disc size never changes', async ({ page }) => {
  const { errors } = await openReal(page, URL, { headshotDelayMs: 1500 });
  const disc = page.getByRole('img', { name: 'Jahmyr Gibbs' }).first();
  await expect(disc).toHaveText('JG');
  const box = await disc.boundingBox();
  expect(box && Math.round(box.width)).toBe(40);
  await expect(disc.locator('img')).toHaveCSS('opacity', '0');
  await expect(disc.locator('img')).toHaveCSS('opacity', '1', { timeout: 6000 });
  const after = await disc.boundingBox();
  expect([Math.round(after?.width ?? 0), Math.round(after?.height ?? 0)]).toEqual([40, 40]);
  expect(errors).toEqual([]);
});
