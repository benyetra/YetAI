import { test, expect, type Page } from '@playwright/test';
import { mkdirSync } from 'fs';
import fixture from './fixtures/arbitrage.json';

// Not in test:ci. Run: ARB_SCREENS=1 NEXT_PUBLIC_ARBITRAGE_ENABLED=1 npx playwright test tests/arbitrage.screens.spec.ts --project=chromium
const OUT = '/Users/byetz/Development/YetAI/YetAI/.factory/arb-web/artifacts/screens';
test.skip(!process.env.ARB_SCREENS, 'set ARB_SCREENS=1 (and NEXT_PUBLIC_ARBITRAGE_ENABLED=1) to capture screenshots');

function authToken(): string {
  const enc = (v: object) => Buffer.from(JSON.stringify(v)).toString('base64url');
  return `${enc({ alg: 'HS256', typ: 'JWT' })}.${enc({ sub: '1', exp: Math.floor(Date.now() / 1000) + 86400 })}.sig`;
}

async function mock(page: Page) {
  const user = { id: 1, email: 'admin@test.com', username: 'admin', is_verified: true, is_premium: true, is_admin: true };
  await page.clock.setFixedTime(new Date('2026-12-10T12:10:00Z'));
  await page.routeWebSocket(/\/ws\//, () => {});
  await page.addInitScript(({ token, u }) => {
    localStorage.setItem('auth_token', token);
    localStorage.setItem('user_data', JSON.stringify(u));
  }, { token: authToken(), u: user });
  const json = (body: unknown) => ({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  await page.route('**/api/**', (route) => route.fulfill(json({ status: 'success' })));
  await page.route('**/api/auth/me', (route) => route.fulfill(json({ status: 'success', user })));
  await page.route(/\/api\/v1\/arbitrage/, (route) => route.fulfill(json(fixture)));
}

for (const s of [{ w: 1440, h: 900, mobile: false }, { w: 390, h: 844, mobile: true }]) {
  test(`arbitrage ${s.w}`, async ({ browser }) => {
    mkdirSync(OUT, { recursive: true });
    const ctx = await browser.newContext({ viewport: { width: s.w, height: s.h }, isMobile: s.mobile, hasTouch: s.mobile, deviceScaleFactor: 2 });
    const page = await ctx.newPage();
    await mock(page);
    await page.goto('/arbitrage');
    await expect(page.getByTestId(s.mobile ? 'arb-card' : 'arb-row')).toHaveCount(5);
    // stale row (id 104) is 4th by edge; open its calculator on the phone so the warning shows
    if (s.mobile) await page.getByTestId('arb-card').nth(3).getByRole('button', { name: 'Calculate' }).click();
    await page.addStyleTag({ content: '*,*::before,*::after{animation:none!important;transition:none!important} nextjs-portal{display:none!important}' });
    await page.waitForTimeout(500);
    const o = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
    expect(o.sw, 'horizontal overflow').toBeLessThanOrEqual(o.iw);
    await page.screenshot({ path: `${OUT}/arbitrage-${s.w}.png`, fullPage: true });
    await ctx.close();
  });
}
