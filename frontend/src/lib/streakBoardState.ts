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
  /** Client-side: hide picks whose edge is below this (a rate, 0.1 = +10%). Picks with no edge are hidden too. */
  minEdge: number | null;
  /** Client-side row order; 'rank' keeps the API order. */
  sort: StreakSort;
  pick: number | null;
}

export type StreakSort = 'rank' | 'edge' | 'hit_rate' | 'price';
export const STREAK_SORTS: Array<[StreakSort, string]> = [
  ['rank', 'Sort: Best match'],
  ['edge', 'Sort: Edge'],
  ['hit_rate', 'Sort: Hit rate'],
  ['price', 'Sort: Price'],
];
/** Min-edge choices, in percentage points. */
export const MIN_EDGE_OPTIONS = [0, 10, 20, 30];
const isSort = (v: string | null): v is StreakSort => STREAK_SORTS.some(([k]) => k === v);

/** Patch that clears every filter (the sort is not a filter and stays). */
export const CLEARED_FILTERS: Partial<BoardState> = { q: '', market: '', game: '', side: '', minPrice: null, minEdge: null };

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
  const edgeRaw = sp.get('min_edge');
  const minEdgePts = edgeRaw == null || edgeRaw === '' ? NaN : Number(edgeRaw);
  const sort = sp.get('sort');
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
    minEdge: Number.isFinite(minEdgePts) ? minEdgePts / 100 : null,
    sort: isSort(sort) ? sort : 'rank',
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
  if (s.minEdge != null) q.set('min_edge', String(Math.round(s.minEdge * 1000) / 10));
  if (s.sort && s.sort !== 'rank') q.set('sort', s.sort);
  if (s.pick != null) q.set('pick', String(s.pick));
  const out = q.toString();
  return out ? `?${out}` : '';
}

/** Server-side params (date/tier/market/side/min_price); game, min edge and sort are client-side. */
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
  !!(s.q || s.market || s.game || s.side || s.minPrice != null || s.minEdge != null);

/** Live picks keep API rank order; withdrawn ones sink below them. */
export function orderPicks(picks: StreakPick[]): StreakPick[] {
  const live = picks.filter((p) => !p.withdrawn_reason);
  const gone = picks.filter((p) => p.withdrawn_reason);
  return [...live, ...gone];
}

export function filterByEdge(picks: StreakPick[], minEdge: number | null | undefined): StreakPick[] {
  if (minEdge == null) return picks;
  // Half a tenth of a point of slack so a displayed "+10.0%" passes a 10% bar despite float noise.
  return picks.filter((p) => p.edge != null && Number.isFinite(p.edge) && p.edge >= minEdge - 0.0005);
}

/** Decimal payout for an American price (higher = better for the bettor). */
const payout = (price: number | null): number | null =>
  price == null || !Number.isFinite(price) || price === 0 ? null : price > 0 ? 1 + price / 100 : 1 + 100 / -price;

const sortValue = (p: StreakPick, sort: StreakSort): number | null =>
  sort === 'edge' ? p.edge : sort === 'hit_rate' ? p.min_rate : sort === 'price' ? payout(p.price) : null;

/**
 * Orders picks for display: withdrawn picks always sink. 'rank' keeps the API order; the others sort
 * high to low with missing values last and API order as the tie-break (stable sort).
 */
export function sortPicks(picks: StreakPick[], sort: StreakSort = 'rank'): StreakPick[] {
  const ordered = orderPicks(picks);
  if (sort === 'rank') return ordered;
  const idx = new Map(ordered.map((p, i) => [p, i]));
  return [...ordered].sort((a, b) => {
    const wa = a.withdrawn_reason ? 1 : 0;
    const wb = b.withdrawn_reason ? 1 : 0;
    if (wa !== wb) return wa - wb;
    const va = sortValue(a, sort);
    const vb = sortValue(b, sort);
    const na = va == null || !Number.isFinite(va);
    const nb = vb == null || !Number.isFinite(vb);
    if (na !== nb) return na ? 1 : -1;
    if (!na && !nb && va !== vb) return (vb as number) - (va as number);
    return (idx.get(a) ?? 0) - (idx.get(b) ?? 0);
  });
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
