import { test, expect, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'fs';
import fx from './fixtures/nfl-streak-api.json';

// Not in test:ci. Run: NFL_BOARD_SCREENS=1 NEXT_PUBLIC_NFL_STREAK_FINDER_UI=1 npx playwright test tests/streak-nfl-board.screens.spec.ts --project=chromium
const OUT = '/Users/byetz/Development/YetAI/YetAI/.factory/nfl-streak-ui/artifacts';
test.skip(!process.env.NFL_BOARD_SCREENS, 'set NFL_BOARD_SCREENS=1');

const enc = (v: object) => Buffer.from(JSON.stringify(v)).toString('base64url');
type Scenario = 'normal' | 'empty' | 'big';

function bigBoard(n: number) {
  const base = fx.board.picks;
  const picks = Array.from({ length: n }, (_, i) => {
    const b = base[i % base.length];
    return { ...b, id: 1000 + i, player_id: `00-${i}`, player_name: `${b.player_name.split(' ')[0]} Player${i}`, tier: i % 3 === 0 ? 'qualified' : 'none' };
  });
  return { ...fx.board, picks, counts: { qualified: Math.ceil(n / 3), near_miss: 0 } };
}

async function mock(page: Page, scenario: Scenario) {
  const token = `${enc({ alg: 'HS256', typ: 'JWT' })}.${enc({ sub: '1', exp: Math.floor(Date.now() / 1000) + 86400 })}.sig`;
  const user = { id: 1, email: 's@test.com', username: 'testuser', is_verified: true, is_premium: true };
  await page.routeWebSocket(/\/ws\//, () => {});
  await page.addInitScript(({ t, u }) => { localStorage.setItem('auth_token', t); localStorage.setItem('user_data', JSON.stringify(u)); }, { t: token, u: user });
  const json = (route: import('@playwright/test').Route, body: unknown) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  await page.route('**/api/**', (r) => json(r, { status: 'success' }));
  await page.route('**/api/auth/me', (r) => json(r, { status: 'success', user }));
  await page.route('https://static.www.nfl.com/**', (r) => r.abort());
  await page.route(/\/api\/v1\/nfl\/streaks/, (r) => {
    const url = new URL(r.request().url());
    if (url.pathname.endsWith('/record')) return json(r, fx.record);
    const week = url.searchParams.get('week');
    if (week === '12') return json(r, fx.board_past);
    if (week === '13') return json(r, fx.board);
    if (scenario === 'empty') return json(r, fx.board_empty_current);
    return json(r, scenario === 'big' ? bigBoard(600) : fx.board);
  });
}

async function settle(page: Page) {
  await page.addStyleTag({ content: '*,*::before,*::after{animation:none!important;transition:none!important} nextjs-portal{display:none!important}' });
  await page.waitForTimeout(500);
  const o = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
  expect(o.sw).toBeLessThanOrEqual(o.iw);
}

for (const s of [{ w: 1440, h: 900 }, { w: 390, h: 844 }]) {
  test.describe(`${s.w}`, () => {
    test.use({ viewport: { width: s.w, height: s.h }, deviceScaleFactor: 2 });
    const shot = async (page: Page, name: string) => { mkdirSync(`${OUT}/screens`, { recursive: true }); await page.screenshot({ path: `${OUT}/screens/t2-${name}-${s.w}.png` }); };

    test('board, all props, search, week nav', async ({ page }) => {
      await mock(page, 'normal');
      await page.goto('/predictions/nfl/streaks');
      await expect(page.getByTestId('streak-row').first()).toBeVisible({ timeout: 20000 });
      await settle(page);
      await shot(page, 'board');
      await page.getByRole('tab', { name: /All props/ }).click();
      await settle(page); await shot(page, 'all');
      await page.getByRole('searchbox', { name: 'Search any player' }).fill('lamb');
      await settle(page); await shot(page, 'search');
      await page.getByRole('searchbox', { name: 'Search any player' }).fill('');
      await page.getByRole('button', { name: 'Previous week' }).click();
      await expect(page).toHaveURL(/season=2026&week=12/);
      await expect(page.getByText(/Graded results · Week 12/)).toBeVisible();
      await settle(page); await shot(page, 'past-week');
      await page.getByRole('button', { name: 'Next week' }).click();
      await expect(page).not.toHaveURL(/week=/);
    });

    test('empty current week', async ({ page }) => {
      await mock(page, 'empty');
      await page.goto('/predictions/nfl/streaks');
      await expect(page.getByText("Lines for Week 14 aren't posted yet")).toBeVisible({ timeout: 20000 });
      await settle(page); await shot(page, 'empty-week');
      await page.getByRole('button', { name: /See Week 13/ }).click();
      await expect(page).toHaveURL(/season=2026&week=13/);
      await expect(page.getByTestId('streak-row').first()).toBeVisible();
    });
  });
}

test('perf: 600-row week', async ({ page }) => {
  await mock(page, 'big');
  const t0 = Date.now();
  await page.goto('/predictions/nfl/streaks?tab=all');
  await expect(page.getByTestId('streak-row').first()).toBeVisible({ timeout: 30000 });
  const load = Date.now() - t0;
  const box = page.getByRole('searchbox', { name: 'Search any player' });
  await box.click();
  const times = await page.evaluate(() => (window as unknown as { __t: number[] }).__t = []);
  void times;
  await page.evaluate(() => {
    const w = window as unknown as { __t: number[] }; w.__t = [];
    document.addEventListener('keydown', () => { const t = performance.now(); setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(() => w.__t.push(performance.now() - t))), 0); }, true);
  });
  for (const ch of 'dak player12') { await box.press(ch === ' ' ? 'Space' : ch); await page.waitForTimeout(150); }
  const t = await page.evaluate(() => (window as unknown as { __t: number[] }).__t);
  await page.waitForTimeout(500);
  const rows = await page.getByTestId('streak-row').count();
  const val = await box.inputValue();
  const sorted = [...t].sort((a, b) => a - b);
  const out = `rows rendered after load: 600; board visible ${load}ms after goto (incl. dev compile)\nkeystroke→2nd frame ms: ${t.map((x) => x.toFixed(0)).join(', ')}\nmedian ${sorted[Math.floor(sorted.length / 2)].toFixed(0)}  max ${sorted[sorted.length - 1].toFixed(0)}  rows after search ${rows} (input '${val}', url ${page.url()})\n`;
  mkdirSync(OUT, { recursive: true });
  writeFileSync(`${OUT}/perf-run-${process.env.PERF_LABEL ?? 'a'}.txt`, out);
});
