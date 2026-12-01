import { parseApiTimestamp } from '@/lib/formatting';
import type { StreakBoardParams, StreakPick, StreakSide, StreakTier } from '@/lib/api/streaks';

/** Everything the board shows that a shared link must reproduce (lives in the URL query). */
export interface BoardState {
  date: string;
  /** Week leagues only (NFL): null/absent = the API's default week. Absent entirely on NBA. */
  season?: number | null;
  week?: number | null;
  tab: StreakTier | 'all';
  /** The URL names `tab=qualified`: the board must not fall back to All props when nothing qualifies. */
  explicitQualified?: boolean;
  /** Player-name search (client-side, over the fetched tab). */
  q: string;
  market: string;
  game: string;
  side: StreakSide | '';
  minPrice: number | null;
  pick: number | null;
}

type Query = { get(name: string): string | null };

const ISO = /^\d{4}-\d{2}-\d{2}$/;

const posInt = (v: string | null): number | null => {
  const n = Number(v);
  return v != null && Number.isInteger(n) && n > 0 ? n : null;
};

export function parseBoardState(sp: Query, today: string, unit: 'day' | 'week' = 'day'): BoardState {
  const date = sp.get('date');
  const side = sp.get('side');
  const price = sp.get('min_price');
  const pick = Number(sp.get('pick'));
  const minPrice = price == null || price === '' ? NaN : Number(price);
  const slate: Partial<BoardState> = unit === 'week'
    ? (() => { const season = posInt(sp.get('season')); const week = posInt(sp.get('week')); return season != null && week != null ? { season, week } : { season: null, week: null }; })()
    : {};
  return {
    date: unit === 'day' && date && ISO.test(date) ? date : today,
    ...slate,
    tab: sp.get('tab') === 'near_miss' ? 'near_miss' : sp.get('tab') === 'all' ? 'all' : 'qualified',
    ...(sp.get('tab') === 'qualified' ? { explicitQualified: true } : {}),
    q: sp.get('q') ?? '',
    market: sp.get('market') ?? '',
    game: sp.get('game') ?? '',
    side: side === 'over' || side === 'under' ? side : '',
    minPrice: Number.isFinite(minPrice) ? minPrice : null,
    pick: Number.isInteger(pick) && pick > 0 ? pick : null,
  };
}

/** Query string for the page URL; defaults are omitted so the plain board stays `/streaks`. */
export function buildBoardQuery(s: BoardState, today: string): string {
  const q = new URLSearchParams();
  if (s.season != null && s.week != null) { q.set('season', String(s.season)); q.set('week', String(s.week)); }
  else if (s.date !== today && s.season === undefined) q.set('date', s.date);
  if (s.tab !== 'qualified' || s.explicitQualified) q.set('tab', s.tab);
  if (s.q) q.set('q', s.q);
  if (s.market) q.set('market', s.market);
  if (s.game) q.set('game', s.game);
  if (s.side) q.set('side', s.side);
  if (s.minPrice != null) q.set('min_price', String(s.minPrice));
  if (s.pick != null) q.set('pick', String(s.pick));
  const out = q.toString();
  return out ? `?${out}` : '';
}

/** Server-side params (date/tier/market/side/min_price); the game filter is client-side. */
export function boardApiParams(s: BoardState): StreakBoardParams {
  // Week leagues (season key present): season + week, or nothing for the default week; never a date.
  const slate: StreakBoardParams = s.season === undefined ? { date: s.date } : s.season != null && s.week != null ? { season: s.season, week: s.week } : {};
  return {
    ...slate,
    tier: s.tab,
    market: s.market || undefined,
    side: s.side || undefined,
    minPrice: s.minPrice ?? undefined,
  };
}

/**
 * No `tab` in the URL and nothing qualified or came close: show All props instead of an empty list
 * (the URL stays as it is until the user picks a tab).
 */
export const fallsBackToAll = (s: Pick<BoardState, 'tab' | 'explicitQualified'>, counts: { qualified: number; near_miss: number } | undefined): boolean =>
  s.tab === 'qualified' && !s.explicitQualified && !!counts && counts.qualified === 0 && counts.near_miss === 0;

export const hasActiveFilters = (s: BoardState): boolean =>
  !!(s.q || s.market || s.game || s.side || s.minPrice != null);

/** Live picks keep API rank order; withdrawn ones sink below them. */
export function orderPicks(picks: StreakPick[]): StreakPick[] {
  const live = picks.filter((p) => !p.withdrawn_reason);
  const gone = picks.filter((p) => p.withdrawn_reason);
  return [...live, ...gone];
}

export function filterByPlayer(picks: StreakPick[], q: string): StreakPick[] {
  const needle = q.trim().toLowerCase();
  return needle ? picks.filter((p) => p.player_name.toLowerCase().includes(needle)) : picks;
}

export function filterByGame(picks: StreakPick[], eventId: string): StreakPick[] {
  return eventId ? picks.filter((p) => p.event_id === eventId) : picks;
}

/** Which empty state to show: 'none' when rows exist; 'filtered' when filters hide everything; 'board' when the board itself is empty. */
export function emptyKind(shownCount: number, s: BoardState): 'none' | 'filtered' | 'board' {
  if (shownCount > 0) return 'none';
  return hasActiveFilters(s) ? 'filtered' : 'board';
}

export interface WeekKey { season: number; week: number }
export const sameWeek = (a: WeekKey | null, b: WeekKey | null) => !!a && !!b && a.season === b.season && a.week === b.week;

/** `a` is an earlier week than `b`. */
export const weekBefore = (a: WeekKey | null, b: WeekKey | null) => !!a && !!b && (a.season < b.season || (a.season === b.season && a.week < b.week));

/**
 * Previous (older) and next (newer) week around `cur`. The API's `weeks` list can omit the current
 * week when it has no lines yet, so the default week (`def`) and `cur` are merged in.
 */
export function weekNav(weeks: WeekKey[], cur: WeekKey | null, def: WeekKey | null): { prev: WeekKey | null; next: WeekKey | null } {
  const all = [...weeks, ...(def ? [def] : []), ...(cur ? [cur] : [])]
    .filter((w, i, a) => a.findIndex((x) => sameWeek(x, w)) === i)
    .sort((a, b) => b.season - a.season || b.week - a.week);
  const i = cur ? all.findIndex((w) => sameWeek(w, cur)) : -1;
  if (i < 0) return { prev: null, next: null };
  return { prev: all[i + 1] ?? null, next: all[i - 1] ?? null };
}

/**
 * A week is past once every game on its slate has kicked off (a board with no games is never past).
 * No "current week" bookkeeping: it holds for the default week after Monday night and for any older week.
 */
export function weekIsPast(games: Array<{ tip_time: string | null }>, now: number = Date.now()): boolean {
  return games.length > 0 && games.every((g) => { const t = parseApiTimestamp(g.tip_time); return !!t && t.getTime() < now; });
}
