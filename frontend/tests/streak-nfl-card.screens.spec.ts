import { test, expect, type Page } from '@playwright/test';
import { mkdirSync } from 'fs';
import fx from './fixtures/nfl-streak-api.json';

// Not in test:ci. Run: NFL_CARD_SCREENS=1 NEXT_PUBLIC_NFL_STREAK_FINDER_UI=1 npx playwright test tests/streak-nfl-card.screens.spec.ts --project=chromium
const OUT = '/Users/byetz/Development/YetAI/YetAI/.factory/nfl-streak-ui/artifacts/screens';
test.skip(!process.env.NFL_CARD_SCREENS, 'set NFL_CARD_SCREENS=1');

const enc = (v: object) => Buffer.from(JSON.stringify(v)).toString('base64url');
async function mock(page: Page) {
  const token = `${enc({ alg: 'HS256', typ: 'JWT' })}.${enc({ sub: '1', exp: Math.floor(Date.now() / 1000) + 86400 })}.sig`;
  const user = { id: 1, email: 's@test.com', username: 'testuser', is_verified: true, is_premium: true };
  await page.routeWebSocket(/\/ws\//, () => {});
  await page.addInitScript(({ t, u }) => { localStorage.setItem('auth_token', t); localStorage.setItem('user_data', JSON.stringify(u)); }, { t: token, u: user });
  const json = (route: import('@playwright/test').Route, body: unknown) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  await page.route('**/api/**', (r) => json(r, { status: 'success' }));
  await page.route('**/api/auth/me', (r) => json(r, { status: 'success', user }));
  await page.route('https://static.www.nfl.com/**', (r) => r.abort());
  await page.route(/\/api\/v1\/nfl\/streaks/, (r) => {
    const p = new URL(r.request().url()).pathname;
    if (p.endsWith('/record')) return json(r, fx.record);
    const m = p.match(/\/streaks\/(\d+)$/);
    if (m) return json(r, (fx.cards as Record<string, unknown>)[m[1]]);
    return json(r, fx.board);
  });
}

for (const s of [{ w: 1440, h: 900 }, { w: 390, h: 844 }]) {
  test.describe(`${s.w}`, () => {
    test.use({ viewport: { width: s.w, height: s.h }, deviceScaleFactor: 2 });
    for (const [name, id] of [['yardage', 302], ['anytime-td', 306]] as const) {
      test(`card-${name}`, async ({ page }) => {
        mkdirSync(OUT, { recursive: true });
        await mock(page);
        await page.goto(`/predictions/nfl/streaks?pick=${id}`);
        await expect(page.getByTestId('streak-card-body')).toBeVisible({ timeout: 20000 });
        await page.addStyleTag({ content: '*,*::before,*::after{animation:none!important;transition:none!important} nextjs-portal{display:none!important}' });
        await page.waitForTimeout(800);
        const panel = page.getByTestId('streak-card-panel');
        const o = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
        expect(o.sw).toBeLessThanOrEqual(o.iw);
        await panel.evaluate((el) => { el.style.maxHeight = 'none'; el.style.height = 'auto'; });
        await panel.screenshot({ path: `${OUT}/t3-card-${name}-${s.w}.png` });
      });
    }
  });
}
