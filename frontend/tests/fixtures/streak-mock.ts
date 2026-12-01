import type { Page, Route } from '@playwright/test';
import {
  streakBoardFixture, streakEmptyBoardFixture, streakGradedBoardFixture,
  streakGradedPickDetailFixture, streakPickDetailFixture, streakRecordFixture,
} from './streak-finder';

type Json = Record<string, unknown>;
export type StreakMode = {
  board?: Json;
  /** Override the board response status/body (paywall, disabled). */
  boardStatus?: number;
  boardBody?: Json;
  detail?: Json;
  /** Per-pick-id detail responses (real fixtures); falls back to `detail`. */
  details?: Record<number, Json>;
};

function authToken(): string {
  const enc = (v: object) => Buffer.from(JSON.stringify(v)).toString('base64url');
  return `${enc({ alg: 'HS256', typ: 'JWT' })}.${enc({ sub: '1', exp: Math.floor(Date.now() / 1000) + 86400 })}.sig`;
}

/** Hermetic mocks for auth + the three streak endpoints. Returns the list of board request URLs seen. */
export async function mockStreaks(page: Page, mode: StreakMode = {}): Promise<string[]> {
  const boardUrls: string[] = [];
  await page.routeWebSocket(/\/ws\//, () => {});
  const user = { id: 1, email: 'streaks@test.com', username: 'testuser', is_verified: true, is_premium: true };
  await page.addInitScript(
    ({ token, u }) => {
      localStorage.setItem('auth_token', token);
      localStorage.setItem('user_data', JSON.stringify(u));
    },
    { token: authToken(), u: user },
  );
  const json = (route: Route, status: number, body: unknown) =>
    route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
  await page.route('**/api/**', (route) => json(route, 200, { status: 'success' }));
  await page.route('**/api/auth/me', (route) => json(route, 200, { status: 'success', user }));
  // Headshots are external: abort so PlayerHeadshot's initials fallback shows (never a flat disc).
  await page.route('https://cdn.nba.com/**', (route) => route.abort());
  await page.route(/\/api\/v1\/nba\/streaks/, (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path.endsWith('/streaks/record')) return json(route, 200, streakRecordFixture);
    const m = path.match(/\/streaks\/(\d+)$/);
    if (m) {
      const own = mode.details?.[Number(m[1])];
      if (own) return json(route, 200, own);
      const base = mode.detail ?? streakPickDetailFixture;
      return json(route, 200, { ...base, pick: { ...base.pick, id: Number(m[1]) } });
    }
    boardUrls.push(route.request().url());
    if (mode.boardStatus) return json(route, mode.boardStatus, mode.boardBody ?? {});
    let board = mode.board ?? streakBoardFixture;
    const date = url.searchParams.get('date');
    if (!mode.board && date && date < '2026-11-30') board = streakGradedBoardFixture;
    const tier = url.searchParams.get('tier');
    const side = url.searchParams.get('side');
    const market = url.searchParams.get('market');
    const picks = board.picks.filter(
      (p: Json) => (!tier || tier === 'all' || p.tier === tier) && (!side || p.side === side) && (!market || p.market === market),
    );
    return json(route, 200, { ...board, picks });
  });
  return boardUrls;
}

export const fixtures = { streakBoardFixture, streakEmptyBoardFixture, streakGradedBoardFixture, streakGradedPickDetailFixture, streakPickDetailFixture };

export function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  // Aborted headshot requests log "Failed to load resource": expected, that is how the fallback is exercised.
  page.on('console', (m) => m.type() === 'error' && !/Failed to load resource/.test(m.text()) && errors.push(`console: ${m.text()}`));
  return errors;
}
