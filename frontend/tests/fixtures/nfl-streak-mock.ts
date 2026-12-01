import type { Page, Route } from '@playwright/test';
import { readFileSync } from 'fs';
import { join } from 'path';
import engine from './nfl-streak-engine-api.json';
import ours from './nfl-streak-api.json';

type Json = Record<string, unknown>;
type PickJ = Json & { id: number; tier: string; side: string; line: number; market: string; tip_time: string; filters: Json[]; result?: string | null; actual_value?: number | null; week?: number };
/** The parts of a board / card payload the mocks read; the rest stays opaque. */
type BoardJ = Json & { picks: PickJ[]; games: Array<Json & { tip_time: string }>; weeks: Json[] };
type CardJ = Json & { pick: Json };
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v));

/** Frozen "now": week 13 (kickoffs Dec 4-8 2026) is ahead, week 12 (derived below) is behind. */
export const NOW = new Date('2026-12-02T15:00:00Z');
const DAY = 86400_000;

export const nfl = {
  board: engine.board as unknown as BoardJ,
  boardAll: engine.board_all as unknown as BoardJ,
  receiving: engine.card_receiving as CardJ,
  td: engine.card_anytime_td as CardJ,
  record: engine.record as Json,
  oursEmpty: ours.board_empty_current as unknown as BoardJ,
};

/** Week 12: every game a week earlier, picks graded. Engine fixtures carry no past week, so it is derived. */
export function pastBoard(): BoardJ {
  const b = clone(nfl.boardAll);
  const back = (iso: string) => new Date(new Date(iso).getTime() - 7 * DAY).toISOString().replace('.000Z', 'Z');
  Object.assign(b, { week: 12, week_label: 'Week 12', previous_week: { season: 2026, week: 11 }, date: '2026-11-26' });
  for (const g of b.games) g.tip_time = back(g.tip_time);
  b.picks.forEach((p, i) => {
    p.tip_time = back(p.tip_time); p.week = 12; p.result = i % 4 === 3 ? 'miss' : 'hit'; p.actual_value = p.line + (p.result === 'hit' ? 12 : -9);
  });
  return b;
}

/** Current week with no lines yet (games may or may not be listed). */
export function emptyBoard(withGames: boolean): BoardJ {
  const b = clone(nfl.board);
  Object.assign(b, { week: 14, week_label: 'Week 14', previous_week: { season: 2026, week: 13 }, picks: [], counts: { qualified: 0, near_miss: 0 } });
  b.weeks = [{ season: 2026, week: 13, label: 'Week 13' }, ...b.weeks.slice(0, 2)].map((w) => w);
  b.games = withGames ? b.games.map((g) => ({ ...g, tip_time: '2026-12-11T01:15:00Z' })) : [];
  return b;
}

/** A neutral-site copy of the board's first pick: null is_home, "vs" matchup, venue chip off (no note: detection must not rely on its text). */
export function withNeutralPick(board: BoardJ): BoardJ {
  const b = clone(board);
  const p = b.picks[0];
  Object.assign(p, { is_home: null, matchup: 'DAL vs PHI' });
  Object.assign(p.filters.find((f) => f.key === 'venue') ?? {}, { label: 'Venue', status: 'off', hits: 0, games: 0, rate: null, min_games: 0, note: null });
  return b;
}

export type NflMode = {
  board?: BoardJ;
  boardStatus?: number;
  boardBody?: Json;
  /** Per-week boards; the default board answers a request that names no week. */
  weeks?: Record<number, BoardJ>;
  details?: Record<number, Json>;
  /** Fail the next N board requests with a 500 (error + retry). */
  failBoard?: number;
};

function authToken(): string {
  const enc = (v: object) => Buffer.from(JSON.stringify(v)).toString('base64url');
  return `${enc({ alg: 'HS256', typ: 'JWT' })}.${enc({ sub: '1', exp: Math.floor(Date.now() / 1000) + 86400 })}.sig`;
}

/** Hermetic mocks (auth, websockets, headshots, the three NFL streak endpoints) plus a frozen clock. Returns the board request URLs. */
export async function mockNflStreaks(page: Page, mode: NflMode = {}): Promise<string[]> {
  const urls: string[] = [];
  let failures = mode.failBoard ?? 0;
  await page.clock.install({ time: NOW });
  await page.routeWebSocket(/\/ws\//, () => {});
  const user = { id: 1, email: 'streaks@test.com', username: 'testuser', is_verified: true, is_premium: true };
  await page.addInitScript(({ token, u }) => {
    localStorage.setItem('auth_token', token);
    localStorage.setItem('user_data', JSON.stringify(u));
  }, { token: authToken(), u: user });
  const json = (route: Route, status: number, body: unknown) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
  await page.route('**/api/**', (route) => json(route, 200, { status: 'success' }));
  await page.route('**/api/auth/me', (route) => json(route, 200, { status: 'success', user }));
  // Headshots are external: CeeDee Lamb's loads (a local PNG), every other URL is broken so the initials fallback shows.
  const png = readFileSync(join(__dirname, 'headshot.png'));
  await page.route('https://static.www.nfl.com/**', (route) => route.request().url().includes('000036358') ? route.fulfill({ status: 200, contentType: 'image/png', body: png }) : route.abort());
  await page.route(/\/api\/v1\/nfl\/streaks/, (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path.endsWith('/streaks/record')) return json(route, 200, nfl.record);
    const m = path.match(/\/streaks\/(\d+)$/);
    if (m) {
      const id = Number(m[1]);
      const own = mode.details?.[id];
      if (own) return json(route, 200, own);
      // The card's pick is the board's pick (so a mutated board pick shows on its card); the log comes from the engine card of its market.
      const pick = [...(mode.board?.picks ?? []), ...nfl.boardAll.picks].find((p) => p.id === id);
      const base = pick?.market === 'anytime_td' ? nfl.td : nfl.receiving;
      return json(route, 200, { ...base, pick: { ...base.pick, ...pick } });
    }
    urls.push(route.request().url());
    if (mode.boardStatus) return json(route, mode.boardStatus, mode.boardBody ?? {});
    if (failures > 0) { failures -= 1; return json(route, 500, { detail: 'boom' }); }
    const week = url.searchParams.get('week');
    let board = week && mode.weeks?.[Number(week)] ? mode.weeks[Number(week)] : week === '12' ? pastBoard() : mode.board ?? nfl.board;
    const tier = url.searchParams.get('tier');
    // The All props tab reads the full board; the other tabs get their tier only.
    if (tier === 'all' && !mode.board && !week) board = nfl.boardAll;
    const side = url.searchParams.get('side');
    const picks = board.picks.filter((p) => (!tier || tier === 'all' || p.tier === tier) && (!side || p.side === side));
    return json(route, 200, { ...board, picks });
  });
  return urls;
}

export function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => m.type() === 'error' && !/Failed to load resource/.test(m.text()) && errors.push(`console: ${m.text()}`));
  return errors;
}
