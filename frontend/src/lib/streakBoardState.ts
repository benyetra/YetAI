import type { StreakBoardParams, StreakPick, StreakSide, StreakTier } from '@/lib/api/streaks';

/** Everything the board shows that a shared link must reproduce (lives in the URL query). */
export interface BoardState {
  date: string;
  tab: StreakTier | 'all';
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

export function parseBoardState(sp: Query, today: string): BoardState {
  const date = sp.get('date');
  const side = sp.get('side');
  const price = sp.get('min_price');
  const pick = Number(sp.get('pick'));
  const minPrice = price == null || price === '' ? NaN : Number(price);
  return {
    date: date && ISO.test(date) ? date : today,
    tab: sp.get('tab') === 'near_miss' ? 'near_miss' : sp.get('tab') === 'all' ? 'all' : 'qualified',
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
  if (s.date !== today) q.set('date', s.date);
  if (s.tab !== 'qualified') q.set('tab', s.tab);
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
  return {
    date: s.date,
    tier: s.tab,
    market: s.market || undefined,
    side: s.side || undefined,
    minPrice: s.minPrice ?? undefined,
  };
}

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
