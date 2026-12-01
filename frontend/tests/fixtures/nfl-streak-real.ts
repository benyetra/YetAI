import type { Page, Route } from '@playwright/test';
import { readFileSync } from 'fs';
import { join } from 'path';
import { mockNflStreaks } from './nfl-streak-mock';
import w13Qualified from './nfl-streak-real/board-w13-qualified.json';
import w13NearMiss from './nfl-streak-real/board-w13-near-miss.json';
import w13All from './nfl-streak-real/board-w13-all.json';
import w12Qualified from './nfl-streak-real/board-w12-qualified.json';
import w12All from './nfl-streak-real/board-w12-all.json';
import w11Neutral from './nfl-streak-real/board-w11-qualified-neutral.json';
import cardTd from './nfl-streak-real/card-td-3604.json';
import cardRec from './nfl-streak-real/card-rec-3723.json';
import cardRest from './nfl-streak-real/card-w12-td-13of23-3116.json';
import cardNeutral from './nfl-streak-real/card-neutral-498.json';

/**
 * Real responses from the NFL engine on real lines (Week 13 default: 0 Qualified, 0 Near Miss; Week 12 final).
 * The All props boards are trimmed to 40 picks; the qualified / near-miss boards carry `games` and `lines_as_of`
 * as the API does on every tab. The week 11 board and the neutral-site card come from the loosened-rules run.
 */
export const real = { w13Qualified, w13NearMiss, w13All, w12Qualified, w12All, w11Neutral };
export const REAL_CARDS: Record<number, unknown> = { 3604: cardTd, 3723: cardRec, 3116: cardRest, 498: cardNeutral };

type Json = Record<string, unknown>;
export type RealMode = {
  /** Old backend: boards of a week carry no games list (past must still come from the week itself). */
  noGames?: boolean;
  /** Fulfil external headshots after this many ms (PNG), instead of the hermetic default. */
  headshotDelayMs?: number;
};

/** Hermetic NFL mocks (auth, clock 2026-12-02) with the board / card routes answered from the real responses. */
export async function mockRealNfl(page: Page, mode: RealMode = {}): Promise<string[]> {
  const urls = await mockNflStreaks(page);
  const json = (route: Route, body: unknown) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  if (mode.headshotDelayMs != null) {
    const png = readFileSync(join(__dirname, 'headshot.png'));
    await page.route('https://static.www.nfl.com/**', async (route) => { await new Promise((r) => setTimeout(r, mode.headshotDelayMs)); await route.fulfill({ status: 200, contentType: 'image/png', body: png }); });
  }
  await page.route(/\/api\/v1\/nfl\/streaks/, (route) => {
    const url = new URL(route.request().url());
    const m = url.pathname.match(/\/streaks\/(\d+)$/);
    if (m) return REAL_CARDS[Number(m[1])] ? json(route, REAL_CARDS[Number(m[1])]) : route.fallback();
    if (url.pathname.endsWith('/streaks/record')) return route.fallback();
    urls.push(route.request().url());
    const week = Number(url.searchParams.get('week') ?? 13);
    const tier = url.searchParams.get('tier') ?? 'qualified';
    const boards: Record<number, Record<string, Json>> = {
      13: { qualified: w13Qualified, near_miss: w13NearMiss, all: w13All },
      12: { qualified: w12Qualified, near_miss: w12Qualified, all: w12All },
      11: { qualified: w11Neutral, near_miss: w11Neutral, all: w11Neutral },
    };
    const board = { ...(boards[week]?.[tier] ?? w13Qualified) } as Json;
    if (mode.noGames) board.games = [];
    return json(route, board);
  });
  return urls;
}
