import { test, expect, type Page } from '@playwright/test';
import { collectErrors, mockStreaks } from './fixtures/streak-mock';
import boardToday from './fixtures/streak-real/board-today.json';
import boardDerived from './fixtures/streak-real/board-today-derived.json';
import boardPast from './fixtures/streak-real/board-past-graded.json';
import push961 from './fixtures/streak-real/card-push-l10-961.json';
import zero835 from './fixtures/streak-real/card-zero-undermin-835.json';
import fallback1088 from './fixtures/streak-real/card-fallback-1088.json';
import low964 from './fixtures/streak-real/card-lowsample-964.json';
import withdrawn1057 from './fixtures/streak-real/card-withdrawn-moved-1057.json';
import noprice1203 from './fixtures/streak-real/card-noprice-1203.json';
import pastVoid1227 from './fixtures/streak-real/card-past-void-1227.json';

// Real backend responses (see tests/fixtures/streak-real/README.md). Round 3 items 1-9.
type Json = Record<string, unknown>;
const URL = '/predictions/nba/streaks';
const details = { 961: push961, 835: zero835, 1088: fallback1088, 964: low964, 1057: withdrawn1057, 1203: noprice1203, 1227: pastVoid1227 } as unknown as Record<number, Json>;
const GAMBLE = 'a[title="Build a one-click betslip on Gambly"]';

async function open(page: Page, path: string, mode: Parameters<typeof mockStreaks>[1] = {}) {
  const errors = collectErrors(page);
  await mockStreaks(page, { board: boardToday as unknown as Json, details, ...mode });
  await page.goto(path);
  return errors;
}
const row = (page: Page, name: string) => page.getByTestId('streak-row').filter({ hasText: name });
const card = (page: Page) => page.getByRole('dialog');

test.describe('round 3: board', () => {
  test('moved line, withdrawn reasons, edge parts, no price, CLV', async ({ page }) => {
    const errors = await open(page, URL, { board: boardDerived as unknown as Json });
    const tatum = row(page, 'Jayson Tatum');
    await expect(tatum.getByTestId('streak-row-moved')).toHaveText('now 26.5 (-105)');
    await expect(tatum.getByTestId('streak-row-edge-parts')).toHaveText('90% hit · 50% implied');
    await expect(row(page, 'Derrick White').getByTestId('streak-row-moved')).toHaveCount(0);
    // withdrawn: reason in words, no Gamble It; unmoved rows show no "now"
    const davis = row(page, 'Anthony Davis');
    await expect(davis.getByTestId('streak-row-withdrawn')).toHaveText('Withdrawn · Line moved');
    await expect(davis.locator(GAMBLE)).toHaveCount(0);
    await expect(row(page, 'Jamal Murray').getByTestId('streak-row-withdrawn')).toHaveText('Withdrawn · Box score history is out of date');
    // null price: "No price", no Gamble It, no edge
    const kcp = row(page, 'Caldwell-Pope');
    await expect(kcp.getByTestId('streak-row-noprice')).toHaveText('No price');
    await expect(kcp.locator(GAMBLE)).toHaveCount(0);
    await expect(kcp.getByTestId('streak-row-edge-parts')).toHaveCount(0);
    await expect(kcp.locator('.sb-edge')).toHaveText('');
    await expect(page.getByTestId('streak-record-clv')).toHaveText('+0.2');
    await expect(page.getByTestId('streak-record')).toContainText('avg CLV +0.2');
    expect(errors).toEqual([]);
  });

  test('real board has no CLV when the API sends none; unknown withdrawn reason reads "Withdrawn"', async ({ page }) => {
    const b = JSON.parse(JSON.stringify(boardToday)) as { picks: Json[] };
    b.picks.find((p) => p.id === 1227)!.withdrawn_reason = 'brand_new_reason';
    await open(page, URL, { board: b as Json });
    await expect(page.getByTestId('streak-record-clv')).toHaveCount(0);
    await expect(row(page, 'Jamal Murray').getByTestId('streak-row-withdrawn')).toHaveText('Withdrawn');
  });

  test('fallback and low-sample chips show percent, sample and a legible marker', async ({ page }) => {
    await open(page, `${URL}?tab=near_miss`);
    const porz = row(page, 'Porzingis');
    const pos = porz.locator('.sb-chip.t-fallback');
    await expect(pos.locator('.sb-chip-label')).toHaveText('Pos·team');
    await expect(pos.locator('.sb-chip-val')).toHaveText(/^\d+%$/);
    await expect(pos.locator('.sb-chip-n')).toHaveText(/^\d+\/\d+$/);
    const embiid = row(page, 'Embiid').locator('.sb-chip.t-low');
    await expect(embiid.locator('.sb-chip-val')).toHaveText(/^\d+%$/);
    await expect(embiid.locator('.sb-chip-n')).toHaveText(/^\d+\/\d+$/);
    await expect(embiid.locator('.sb-chip-n')).toHaveClass(/is-marked/);
    await expect(embiid).toHaveAttribute('title', /min 10/);
    await expect(embiid).not.toContainText('min');
  });

  test('past date: void gets a neutral badge, unknown results get none', async ({ page }) => {
    const b = JSON.parse(JSON.stringify(boardPast)) as { picks: Json[] };
    b.picks.find((p) => p.id === 962)!.result = 'something_new';
    const errors = await open(page, `${URL}?date=2026-11-29`, { board: b as Json });
    await expect(row(page, 'Jamal Murray').locator('.sb-result')).toHaveText('Void');
    await expect(row(page, 'Jamal Murray').locator('.sb-result')).toHaveClass(/r-void/);
    await expect(row(page, 'Jayson Tatum').locator('.sb-result')).toHaveCount(0);
    await expect(page.getByText('something_new')).toHaveCount(0);
    expect(errors).toEqual([]);
  });
});

test.describe('round 3: card', () => {
  test('push in L10: title from the filter, push drawn outlined and labelled', async ({ page }) => {
    const errors = await open(page, `${URL}?pick=961`);
    const l10 = card(page).getByTestId('streak-last10');
    await expect(l10).toContainText('Last 10 · 10 of 10 over 22');
    await expect(l10).toContainText('Push (not counted)');
    await expect(l10.locator('.recharts-bar-rectangle')).toHaveCount(11);
    const push = l10.locator('.recharts-bar-rectangle path[fill="none"]');
    await expect(push).toHaveCount(1);
    await expect(l10.locator('tbody')).toContainText('push, not counted');
    expect(errors).toEqual([]);
  });

  test('L10 note "incl. last season" is visible next to the title', async ({ page }) => {
    await open(page, `${URL}?pick=964`);
    await expect(card(page).getByTestId('streak-last10-note')).toBeVisible();
    await expect(card(page).getByTestId('streak-last10-note')).toContainText('incl. last season');
  });

  test('zero-value and under-minute bars still draw', async ({ page }) => {
    await open(page, `${URL}?pick=835`);
    const season = card(page).getByTestId('streak-season');
    await expect(season.locator('.recharts-bar-rectangle').first()).toBeVisible();
    await page.waitForTimeout(1500); // bar entrance animation
    const heights = await season.locator('.recharts-bar-rectangle path').evaluateAll((els) => els.map((e) => (e as SVGPathElement).getBBox().height));
    expect(heights.length).toBeGreaterThan(10);
    heights.forEach((h) => expect(h).toBeGreaterThanOrEqual(2));
    await expect(season.locator('tbody')).toContainText(': 0 — under 10 min, not counted');
  });

  test('season log: current season by default; toggle adds earlier seasons with a labelled boundary and years', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    const season = card(page).getByTestId('streak-season');
    const bars = season.locator('.recharts-bar-rectangle');
    await expect(bars.first()).toBeVisible();
    const before = await bars.count();
    await expect(season.getByTestId('streak-season-boundary')).toHaveCount(0);
    await expect(season).not.toContainText('2025-26');
    await card(page).getByTestId('streak-season-toggle-position').click();
    await expect(season.getByTestId('streak-season-boundary').first()).toBeAttached();
    expect(await bars.count()).toBeGreaterThan(before);
    await expect(season.locator('svg text', { hasText: '2025-26' }).first()).toBeVisible();
    await expect(season.locator('svg text', { hasText: '2026-27' }).first()).toBeVisible();
    await expect(season.locator('.sr-only', { hasText: /Season boundary .*2025-26 \| 2026-27/ })).toHaveCount(1);
    await expect(season.locator('tbody')).toContainText(/\d+\/\d+\/2\d vs|@/);
    await expect(season.locator('.recharts-xAxis .recharts-cartesian-axis-tick-value').first()).toContainText(/\d+\/\d+\/\d{2}/);
    // back to All: current season only again
    await card(page).getByTestId('streak-season-toggle-all').click();
    await expect(season.getByTestId('streak-season-boundary')).toHaveCount(0);
    await expect(bars).toHaveCount(before);
  });

  test('season log: fills the card when bars fit, keeps a y-axis, boundary label renders with earlier seasons', async ({ page }) => {
    await open(page, `${URL}?pick=835`);
    const season = card(page).getByTestId('streak-season');
    const scroll = season.getByTestId('streak-season-scroll');
    await expect(season.locator('.recharts-bar-rectangle').first()).toBeVisible();
    await page.waitForTimeout(300);
    const m = await scroll.evaluate((el) => ({ cw: el.clientWidth, w: (el.firstElementChild as HTMLElement).getBoundingClientRect().width }));
    expect(m.w).toBeGreaterThanOrEqual(m.cw - 2);
    await expect(season.getByTestId('streak-season-yaxis').locator('.recharts-yAxis .recharts-cartesian-axis-tick-value').first()).toBeAttached();
    await open(page, `${URL}?pick=961`);
    await card(page).getByTestId('streak-season-toggle-position').click();
    const labels = card(page).getByTestId('streak-season').getByTestId('streak-season-boundary');
    await expect(labels.first()).toContainText('2024-25');
    await expect(labels.last()).toContainText('2025-26');
    await expect(labels.last()).toContainText('2026-27');
  });

  test('fallback pick: season toggle names the team, count equals the filter games; ladder without prices drops the price line', async ({ page }) => {
    await open(page, `${URL}?pick=1088`);
    const t = card(page).getByTestId('streak-season-toggle-position');
    await expect(t).toContainText(/vs [A-Z]{2,3} \(team\)/);
    await expect(t).not.toContainText('Hukporti');
    await expect(t).toContainText('20');
    const d = JSON.parse(JSON.stringify(fallback1088)) as { pick?: { ladder?: { price: unknown; book: unknown }[] }; ladder?: { price: unknown; book: unknown }[] };
    (d.pick?.ladder ?? d.ladder ?? []).forEach((r) => { r.price = null; r.book = null; });
    await open(page, `${URL}?pick=1088`, { details: { ...details, 1088: d as Json } });
    await expect(card(page).getByTestId('streak-ladder')).not.toContainText('—');
  });

  test('withdrawn card: banner, muted tier and edge, no Gamble It, moved line', async ({ page }) => {
    await open(page, `${URL}?pick=1057`);
    const c = card(page);
    await expect(c.getByTestId('streak-card-withdrawn')).toContainText('Withdrawn · Line moved');
    await expect(c.getByTestId('streak-card-withdrawn')).toContainText('no longer a live pick');
    await expect(c.getByTestId('streak-card-tier')).toHaveText('was Qualified');
    await expect(c.getByTestId('streak-card-moved')).toContainText('now 12.5');
    await expect(c.locator(GAMBLE)).toHaveCount(0);
  });

  test('null price: "No price", no edge, no Gamble It', async ({ page }) => {
    await open(page, `${URL}?pick=1203`);
    const c = card(page);
    await expect(c.getByTestId('streak-card-noprice')).toHaveText('No price');
    await expect(c.getByTestId('streak-card-edge')).toHaveCount(0);
    await expect(c.locator(GAMBLE)).toHaveCount(0);
  });

  test('edge sentence and the fall-back-toward-average note', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    const e = card(page).getByTestId('streak-card-edge');
    await expect(e).toContainText('Lowest hit rate 90% vs 52% implied by -110 (edge +37.6%)');
    await expect(e).toContainText('Past hit rates tend to fall back toward average; this is a filter, not a probability.');
  });

  test('fallback pick: matchup table explains the team fallback', async ({ page }) => {
    await open(page, `${URL}?pick=1088`);
    const m = card(page).getByTestId('streak-matchup-fallback');
    await expect(m).toContainText('Fewer than 3 games vs Ariel Hukporti');
    await expect(m).toContainText('games vs the whole team');
  });

  test('void result shows a neutral badge in the card', async ({ page }) => {
    const b = JSON.parse(JSON.stringify(boardPast)) as { picks: Json[] };
    await open(page, `${URL}?date=2026-11-29&pick=1227`, { board: b as Json });
    await expect(card(page).getByTestId('streak-card-result')).toHaveText('Void');
    await expect(card(page).getByTestId('streak-card-result')).toHaveClass(/badge-pending/);
  });
});

test.describe('round 3: phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('season log opens scrolled to the newest game; tapping a bar uses the readout, not a floating tooltip', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    const scroll = card(page).getByTestId('streak-season-scroll');
    await expect(scroll).toBeVisible();
    await page.waitForTimeout(400);
    const m = await scroll.evaluate((el) => ({ sl: el.scrollLeft, sw: el.scrollWidth, cw: el.clientWidth }));
    expect(m.sw).toBeGreaterThan(m.cw);
    expect(m.sl + m.cw).toBeGreaterThanOrEqual(m.sw - 2);
    const bars = scroll.locator('.recharts-bar-rectangle');
    await bars.last().tap();
    await expect(card(page).getByTestId('streak-season-readout')).toContainText('11/27');
    const tipBox = await scroll.locator('.recharts-tooltip-wrapper .mono').count();
    expect(tipBox).toBe(0);
  });

  test('chips at 390: low sample and fallback fit without clipping', async ({ page }) => {
    await open(page, `${URL}?tab=near_miss`);
    for (const who of ['Embiid', 'Porzingis']) {
      const chips = row(page, who).first().locator('.sb-chip');
      await expect(chips).toHaveCount(5);
      const fit = await chips.evaluateAll((els) => els.every((e) => e.scrollWidth <= e.clientWidth + 1 && e.querySelector('.sb-chip-n')!.scrollWidth <= e.clientWidth));
      expect(fit).toBe(true);
    }
  });
});
