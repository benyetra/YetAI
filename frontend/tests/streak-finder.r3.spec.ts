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
    await expect(tatum.getByTestId('streak-row-moved')).toHaveText('Line moved 25.5 → 26.5 (-105)');
    await expect(tatum.locator(GAMBLE)).toHaveCount(0); // the published line is not on offer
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
    await expect(kcp.locator('.sb-edge')).toHaveText('n/a');
    await expect(kcp.locator('.sb-edge')).toHaveAttribute('title', 'no price');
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
    // An unrecognised result is treated as not graded yet: neutral "Pending", never the raw value.
    await expect(row(page, 'Jayson Tatum').filter({ hasText: 'PTS' }).locator('.sb-result')).toHaveText('Pending');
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
    const errors = await open(page, `${URL}?pick=961`);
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
    await expect(season.locator('tbody')).toContainText(/[A-Z][a-z]{2} \d+ '2\d vs|@/);
    await expect(season.locator('.recharts-xAxis .recharts-cartesian-axis-tick-value').first()).toContainText(/[A-Z][a-z]{2} \d+ '\d{2}/);
    // back to All: current season only again
    await card(page).getByTestId('streak-season-toggle-all').click();
    await expect(season.getByTestId('streak-season-boundary')).toHaveCount(0);
    await expect(bars).toHaveCount(before);
    // Every toggle, across seasons and back, renders without SVG attribute errors (NaN coordinates).
    for (const k of ['position', 'venue', 'rest', 'l10', 'position', 'all']) {
      await card(page).getByTestId(`streak-season-toggle-${k}`).click();
      await page.waitForTimeout(150);
    }
    expect(errors).toEqual([]);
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
    await expect(c.getByTestId('streak-card-moved')).toContainText('Line moved 9.5 → 12.5');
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
    await expect(e).toContainText('Lowest: Away 9/10 (90%) vs 52% implied by -110 (edge +37.6%)');
    await expect(e).toContainText('Past hit rates tend to fall back toward average; this is a filter, not a probability.');
  });

  test('fallback pick: matchup table explains the team fallback', async ({ page }) => {
    await open(page, `${URL}?pick=1088`);
    const m = card(page).getByTestId('streak-matchup-fallback');
    await expect(m).toHaveText('0 games vs Ariel Hukporti, so the position filter used 20 games vs NYK.');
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

// Round 3, pass 2 (crit3 triage).
const clone = <T,>(o: T): T => JSON.parse(JSON.stringify(o));

test.describe('r3-f2: board', () => {
  test('#1 price-only move keeps Gamble It and shows a muted "now"; #12 moved text is never struck through', async ({ page }) => {
    const b = clone(boardDerived) as { picks: Json[] };
    const white = b.picks.find((p) => p.id === 835)!;
    white.current_line = white.line; white.current_price = -105;
    await open(page, URL, { board: b as Json });
    const r = row(page, 'Derrick White');
    await expect(r.getByTestId('streak-row-moved')).toHaveText('now -105');
    await expect(r.getByTestId('streak-row-moved')).not.toHaveClass(/is-line/);
    await expect(r.locator(GAMBLE)).toHaveCount(1);
    const davis = row(page, 'Anthony Davis');
    await expect(davis.getByTestId('streak-row-moved')).toHaveText('Line moved 9.5 → 12.5');
    await expect(davis.locator('.sb-prop-old')).toHaveCSS('text-decoration-line', 'line-through');
    await expect(davis.getByTestId('streak-row-moved')).not.toHaveCSS('text-decoration-line', 'line-through');
    await expect(davis.locator('.sb-name')).not.toHaveCSS('text-decoration-line', 'line-through');
  });

  test('#11/#13 withdrawn row: neutral chips without glyphs, edge cell is a dash', async ({ page }) => {
    await open(page, URL, { board: boardDerived as unknown as Json });
    const davis = row(page, 'Anthony Davis');
    await expect(davis.locator('.sb-chip.is-void')).toHaveCount(5);
    await expect(davis.locator('.sb-chip.t-pass')).toHaveCount(0);
    await expect(davis.locator('.sb-chip-val span')).toHaveCount(0);
    await expect(davis.locator('.sb-edge')).toHaveText('—');
    await expect(davis.getByTestId('streak-row-edge-parts')).toHaveCount(0);
  });

  test('#2 past withdrawn pick graded at its published line says "as published"; void stays plain', async ({ page }) => {
    await open(page, `${URL}?date=2026-11-29`, { board: boardPast as unknown as Json });
    await expect(row(page, 'Anthony Davis').locator('.sb-result')).toHaveText('Hit · 12 · as published');
    await expect(row(page, 'Jamal Murray').locator('.sb-result')).toHaveText('Void');
    await expect(row(page, 'Jimmy Butler').locator('.sb-result')).toHaveText('Hit · 25');
  });

  test('#3 freshness: prices but no timestamp reads "Line time unavailable"; "not yet posted" only without prices', async ({ page }) => {
    await open(page, URL, { board: boardToday as unknown as Json });
    await expect(page.getByTestId('streak-freshness')).toContainText('Line time unavailable');
    await expect(page.getByTestId('streak-freshness')).not.toContainText('not yet posted');
    const b = clone(boardToday) as { picks: Json[] };
    b.picks.forEach((p) => { p.price = null; p.best_price = null; });
    await open(page, URL, { board: b as Json });
    await expect(page.getByTestId('streak-freshness')).toContainText('Lines not yet posted');
  });

  test('#4 record strip names the tier it shows', async ({ page }) => {
    await open(page, URL, { board: boardToday as unknown as Json });
    await expect(page.getByTestId('streak-record')).toContainText('Qualified record · last 30 days');
    await page.getByRole('tab', { name: /Near Miss/ }).click();
    await expect(page.getByTestId('streak-record')).toContainText('Near Miss record · last 30 days');
  });

  test('#18/#20/#21 edge tooltip, no-price n/a, long names truncate with a title', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, URL, { board: boardDerived as unknown as Json });
    await expect(page.locator('.sb-head span.r')).toHaveAttribute('title', 'Hit rate minus implied probability; not expected value');
    await expect(row(page, 'Jimmy Butler').locator('.sb-edge')).toHaveAttribute('title', 'Hit rate minus implied probability; not expected value');
    const kcp = row(page, 'Caldwell-Pope');
    const name = kcp.locator('.sb-name');
    await expect(name).toHaveAttribute('title', 'Kentavious Caldwell-Pope');
    await expect(name).toHaveCSS('text-overflow', 'ellipsis');
    const [nb, pb] = await Promise.all([name.boundingBox(), kcp.locator('.sb-prop').boundingBox()]);
    expect(nb!.x + nb!.width).toBeLessThanOrEqual(pb!.x + 1);
  });
});

test.describe('r3-f2: card', () => {
  test('#11 withdrawn card body is muted and the edge sentence is replaced by the reason', async ({ page }) => {
    await open(page, `${URL}?pick=1057`);
    const c = card(page);
    await expect(c.getByTestId('streak-card-body')).toHaveAttribute('data-muted', 'true');
    await expect(c.getByTestId('streak-card-body')).toHaveCSS('opacity', '0.5');
    await expect(c.getByTestId('streak-card-edge')).toHaveText('Edge not shown: pick withdrawn (line now 12.5)');
    await expect(c.getByTestId('streak-card-edge')).not.toContainText('Lowest');
    await expect(c.getByTestId('streak-last10')).toBeVisible(); // data stays reachable
    await expect(c.getByTestId('streak-card-moved')).toHaveClass(/is-line/);
  });

  test('#1 moved (not withdrawn) card hides Gamble It and shows the amber tag', async ({ page }) => {
    const d = clone(push961) as { pick: Json };
    d.pick.current_line = 23; d.pick.current_price = -105;
    await open(page, `${URL}?pick=961`, { details: { ...details, 961: d as Json } });
    await expect(card(page).getByTestId('streak-card-moved')).toHaveText('Line moved 22 → 23 (-105)');
    await expect(card(page).locator(GAMBLE)).toHaveCount(0);
    await expect(card(page).getByTestId('streak-card-body')).not.toHaveAttribute('data-muted', 'true');
  });

  test('#2 past withdrawn card: result pill "as published"', async ({ page }) => {
    const d = clone(withdrawn1057) as { pick: Json };
    d.pick.result = 'hit'; d.pick.actual_value = 12;
    await open(page, `${URL}?date=2026-11-29&pick=1057`, { board: boardPast as unknown as Json, details: { ...details, 1057: d as Json } });
    await expect(card(page).getByTestId('streak-card-result')).toHaveText('Hit · 12 · as published');
  });

  test('#5/#6/#7 pills count counted games, say when they span seasons; summary line; L10 title', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    const c = card(page);
    const season = c.getByTestId('streak-season');
    await expect(c.getByTestId('streak-season-toggle-l10')).toContainText(/L10 10$/);
    await expect(c.getByTestId('streak-season-toggle-position')).toContainText(/ \d+ · \d+ szn$/);
    await expect(c.getByTestId('streak-season-toggle-all')).not.toContainText('szn');
    await expect(season.getByTestId('streak-season-summary')).toHaveText(/^\d+ games · \d+ counted · \d+ pushes?$/);
    await c.getByTestId('streak-season-toggle-l10').click();
    await expect(season.getByTestId('streak-season-summary')).toContainText('highlighted');
    await expect(c.getByTestId('streak-last10')).toContainText('Last 10 · 10 of 10 over 22, 1 push not counted');
    await open(page, `${URL}?pick=835`);
    await expect(card(page).getByTestId('streak-season-summary')).toHaveText(/^\d+ games · \d+ counted · 2 under 10 min$/);
  });

  test('scorecard shows exactly the five filters (no informational rows)', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    const score = card(page).getByTestId('streak-scorecard');
    await expect(score.getByRole('meter')).toHaveCount(5);
    await expect(score).not.toContainText('Context');
    await expect(score.getByTestId('breakdown-threshold')).toHaveCount(5);
  });

  test('#9/#10 hatched legend swatch; zero bars are at least 6px with a "0" label; counted 0 is a plain bar', async ({ page }) => {
    await open(page, `${URL}?pick=835`);
    const season = card(page).getByTestId('streak-season');
    await expect(season.locator('[data-swatch="hatch"]')).toHaveCount(1);
    await expect(season.locator('[data-swatch="line"]')).toHaveCount(1);
    await expect(season.getByTestId('streak-zero-label').first()).toBeVisible();
    await page.waitForTimeout(1500);
    const heights = await season.locator('.recharts-bar-rectangle path').evaluateAll((els) => els.map((e) => (e as SVGPathElement).getBBox().height));
    heights.forEach((h) => expect(h).toBeGreaterThanOrEqual(5.5));
  });

  test('#14/#15 scorecard keeps the numbers: fallback and low sample', async ({ page }) => {
    await open(page, `${URL}?pick=1088`);
    const pos = card(page).getByTestId('streak-scorecard').getByRole('meter', { name: /Pos/ });
    await expect(card(page).getByTestId('streak-scorecard')).toContainText("20/20 · 100% · vs team (fallback) · can't qualify");
    await expect(pos.locator('[data-bar-style="hatch"]')).toHaveCount(1);
    await open(page, `${URL}?pick=964`);
    await expect(card(page).getByTestId('streak-scorecard')).toContainText('9/9 · 100% · need 10');
    await expect(card(page).getByTestId('streak-scorecard').locator('[data-bar-style="hatch"]')).toHaveCount(1);
  });

  test('#19 edge sentence names the weakest filter', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    await expect(card(page).getByTestId('streak-card-edge')).toContainText('Lowest: Away 9/10 (90%)');
    await expect(card(page).getByTestId('streak-card-edge')).toHaveAttribute('title', 'Hit rate minus implied probability; not expected value');
  });

  test('#22 dashed swatches on the line legends', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    await expect(card(page).getByTestId('streak-last10').locator('[data-swatch="line"]')).toHaveCount(1);
    await expect(card(page).getByTestId('streak-ladder').locator('[data-swatch="line"]')).toHaveCount(1);
  });

  test('#23/#24 boundary labels stay inside the plot, ticks are not cut, dimmed bars keep hue at 35%', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    const season = card(page).getByTestId('streak-season');
    await card(page).getByTestId('streak-season-toggle-position').click();
    const scroll = season.getByTestId('streak-season-scroll');
    await expect(season.getByTestId('streak-season-boundary').first()).toBeAttached();
    await page.waitForTimeout(600);
    const box = await scroll.boundingBox();
    for (const t of await season.getByTestId('streak-season-boundary').locator('text').all()) {
      const b = await t.boundingBox();
      if (b && b.x + b.width > box!.x && b.x < box!.x + box!.width) {
        expect(b.x).toBeGreaterThanOrEqual(box!.x - 1);
        expect(b.x + b.width).toBeLessThanOrEqual(box!.x + box!.width + 1);
      }
    }
    for (const t of await season.locator('.recharts-xAxis .recharts-cartesian-axis-tick-value').all()) {
      const b = await t.boundingBox();
      if (b && b.x + b.width > box!.x && b.x < box!.x + box!.width) {
        expect(b.x).toBeGreaterThanOrEqual(box!.x - 1);
        expect(b.x + b.width).toBeLessThanOrEqual(box!.x + box!.width + 1);
      }
    }
    await card(page).getByTestId('streak-season-toggle-l10').click();
    const ops = await season.locator('.recharts-bar-rectangle path').evaluateAll((els) => els.map((e) => [e.getAttribute('fill'), e.getAttribute('fill-opacity')]));
    expect(ops.some(([f, o]) => f === 'var(--accent)' && o === '0.35')).toBe(true);
    expect(ops.some(([f, o]) => f === 'var(--text-4)' && o === '0.35')).toBe(true);
    expect(ops.some(([, o]) => o === '0.22')).toBe(false);
  });

  test('#25 ladder: Today tag, "Line" caption, Under title', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    await expect(card(page).getByTestId('streak-ladder-today')).toHaveText('Today');
    await expect(card(page).getByTestId('streak-ladder-caption')).toHaveText('Line');
    const d = clone(push961) as { pick: Json };
    d.pick.side = 'under';
    await open(page, `${URL}?pick=961`, { details: { ...details, 961: d as Json } });
    await expect(card(page).getByTestId('streak-ladder')).toContainText('hit rate Under X');
  });
});

test.describe('r3-f2: phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  test('#23 pill row fades at the right edge while it scrolls', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    await expect(card(page).getByTestId('streak-season-pills-fade')).toBeAttached();
    await card(page).getByTestId('streak-season-pills').evaluate((el) => { el.scrollLeft = el.scrollWidth; });
    await expect(card(page).getByTestId('streak-season-pills-fade')).toHaveCount(0);
  });
});

test.describe('round 4', () => {
  test('past date: a moved line keeps its tag on row and card; an ungraded pick shows Pending', async ({ page }) => {
    const b = JSON.parse(JSON.stringify(boardPast)) as { picks: Json[] };
    const moved = b.picks.find((p) => p.id === 837)!; // Eric Gordon AST Under 2.5 (qualified)
    moved.current_line = 3.5;
    moved.result = null;
    moved.actual_value = null;
    const d = JSON.parse(JSON.stringify(push961)) as { pick: Json };
    Object.assign(d.pick, { ...moved, line: 2.5, current_line: 3.5, result: null, actual_value: null });
    const errors = await open(page, `${URL}?date=2026-11-29`, { board: b as Json, details: { ...details, 837: d as Json } });
    const r = row(page, 'Eric Gordon');
    await expect(r.getByTestId('streak-row-moved')).toContainText('Line moved 2.5 → 3.5');
    await expect(r.locator('.sb-result')).toHaveText('Pending');
    await r.getByRole('button', { name: /Open Eric Gordon/ }).click();
    await expect(card(page)).toContainText('Line moved 2.5 → 3.5');
    await expect(card(page).getByTestId('streak-card-result')).toHaveText('Pending');
    await expect(card(page).locator(GAMBLE)).toHaveCount(0);
    expect(errors).toEqual([]);
  });
});

test.describe('round 4: phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  test('a game-log toggle scrolls its first highlighted game into view', async ({ page }) => {
    await open(page, `${URL}?pick=961`);
    const scroll = card(page).getByTestId('streak-season-scroll');
    await expect(scroll.locator('.recharts-bar-rectangle').first()).toBeAttached();
    await page.waitForTimeout(300);
    const atEnd = await scroll.evaluate((el) => el.scrollLeft);
    await card(page).getByTestId('streak-season-toggle-position').click();
    await page.waitForTimeout(400);
    const v = await scroll.evaluate((el) => {
      const box = el.getBoundingClientRect();
      const bars = Array.from(el.querySelectorAll('.recharts-bar-rectangle path, .recharts-bar-rectangle rect')) as SVGGraphicsElement[];
      const lit = bars.find((b) => Number(getComputedStyle(b).opacity) > 0.9 && Number(b.getAttribute('opacity') ?? b.getAttribute('fill-opacity') ?? 1) > 0.9);
      const r = lit?.getBoundingClientRect();
      return { left: el.scrollLeft, inView: !!r && r.right > box.left && r.left < box.right };
    });
    expect(v.left).toBeLessThan(atEnd);
    expect(v.inView).toBe(true);
  });
});
