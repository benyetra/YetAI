import { apiRequest } from '@/lib/api-config';

export type StreakTier = 'qualified' | 'near_miss';
export type StreakSide = 'over' | 'under';
export type StreakFilterStatus =
  | 'pass'
  | 'near'
  | 'fail'
  | 'low_sample'
  | 'fallback'
  | 'off'
  | 'info';
export type StreakResult = 'hit' | 'miss' | 'push' | 'void';

export interface StreakFilter {
  key: string;
  label: string;
  hits: number;
  games: number;
  rate: number | null;
  min_games: number;
  status: StreakFilterStatus;
  note: string | null;
}

export interface StreakMatchupPlayer {
  id: number | null;
  name: string;
  source: string;
}

/** Opponent-defense context on an NFL pick (the Def chip's source). */
export interface StreakDefense {
  abbr: string;
  tier: 'soft' | 'average' | 'tough' | null;
  rank: number | null;
  of: number;
  stat_label: string;
  value: number;
  basis: string;
}

export interface StreakPick {
  id: number;
  /** NBA: numeric id. NFL: GSIS string such as "00-0033873". */
  player_id: number | string;
  player_name: string;
  team_abbr: string;
  opponent_abbr: string;
  /** null: neutral-site game (NFL), matchup reads "DAL vs PHI". */
  is_home: boolean | null;
  event_id: string;
  matchup: string;
  tip_time: string | null;
  market: string;
  market_label: string;
  side: StreakSide;
  line: number;
  price: number | null;
  book: string | null;
  best_price: number | null;
  best_book: string | null;
  current_line: number | null;
  /** Latest price at the current line; null when unknown. Only differs from `price` after a move. */
  current_price: number | null;
  /** 'none' only appears on the All props tab (scored, below the bar). */
  tier: StreakTier | 'none';
  near_miss_reason: string | null;
  near_miss_detail: string | null;
  filters: StreakFilter[];
  min_rate: number | null;
  implied_prob: number | null;
  edge: number | null;
  total_games: number;
  rank: number | null;
  matchup_player: StreakMatchupPlayer | null;
  warnings: string[];
  withdrawn_reason: string | null;
  result: StreakResult | null;
  actual_value: number | null;
  // NFL only: absent on NBA payloads.
  position?: string | null;
  headshot_url?: string | null;
  week?: number | null;
  game_date?: string | null;
  defense?: StreakDefense | null;
}

export interface StreakGame {
  event_id: string;
  matchup: string;
  away_abbr: string;
  home_abbr: string;
  tip_time: string | null;
}

export interface StreakTierRecord {
  picks: number;
  hits: number;
  misses: number;
  pushes: number;
  hit_rate: number | null;
  units: number;
  roi: number | null;
  avg_line_clv: number | null;
}

export interface StreakBoardRecord {
  days: number;
  qualified: StreakTierRecord;
  near_miss: StreakTierRecord;
}

export interface StreakWeek {
  season: number;
  week: number;
  label: string;
}

export interface StreakBoard {
  date: string;
  run_at: string | null;
  lines_as_of: string | null;
  /** NBA: "projected"/"confirmed" or ''. NFL: null. */
  starters: string | null;
  position_filter_enabled: boolean;
  counts: { qualified: number; near_miss: number };
  markets: string[];
  games: StreakGame[];
  record: StreakBoardRecord | null;
  picks: StreakPick[];
  // NFL only: absent on NBA payloads.
  season?: number;
  week?: number;
  week_label?: string;
  /** NFL: whether this week's injury report is in. null/absent: unknown, show nothing. */
  availability?: 'reported' | 'report_pending' | null;
  previous_week?: { season: number; week: number } | null;
  weeks?: StreakWeek[];
}

export interface StreakGameLogEntry {
  game_id: number;
  date: string;
  season: string;
  opponent_abbr: string;
  is_home: boolean | null;
  days_rest: number | null;
  minutes: number | null;
  /** NFL only. */
  week?: number | null;
  /** NFL only: share of the team's offensive snaps (0-1). */
  snap_pct?: number | null;
  value: number;
  counted: boolean;
  excluded_reason: string | null;
  result: StreakResult | null;
  in: Record<string, boolean>;
}

export interface StreakLadderStep {
  offset: number;
  line: number;
  hits: number;
  games: number;
  rate: number | null;
  price: number | null;
  book: string | null;
}

export interface StreakMatchupGame {
  date: string;
  opponent_abbr: string;
  value: number;
  minutes: number | null;
  opponent_player_minutes: number | null;
  result: StreakResult | null;
  // NFL only.
  season?: string;
  week?: number | null;
  snap_pct?: number | null;
}

export interface StreakPickDetail {
  pick: StreakPick;
  game_log: StreakGameLogEntry[];
  ladder: StreakLadderStep[];
  matchup_games: StreakMatchupGame[];
}

export interface StreakMarketRecord {
  tier: StreakTier;
  market: string;
  market_label: string;
  picks: number;
  hits: number;
  misses: number;
  pushes: number;
  hit_rate: number | null;
  units: number;
  roi: number | null;
}

export interface StreakRecord {
  days: number;
  from: string | null;
  to: string | null;
  tiers: { qualified: StreakTierRecord; near_miss: StreakTierRecord };
  by_market: StreakMarketRecord[];
}

/** Non-OK API response: `status` tells 403 (paywall) from 404 `streak_finder_disabled` from the rest. */
export class StreakApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail || `HTTP ${status}`);
    this.name = 'StreakApiError';
    this.status = status;
    this.detail = detail;
  }
}

type Raw = Record<string, unknown>;

const num = (v: unknown, fallback = 0): number => {
  const n = typeof v === 'number' ? v : v == null || v === '' ? NaN : Number(v);
  return Number.isFinite(n) ? n : fallback;
};
const numOrNull = (v: unknown): number | null => {
  const n = typeof v === 'number' ? v : v == null || v === '' ? NaN : Number(v);
  return Number.isFinite(n) ? n : null;
};
const str = (v: unknown, fallback = ''): string => (v == null ? fallback : String(v));
const strOrNull = (v: unknown): string | null => (v == null || v === '' ? null : String(v));
const rec = (v: unknown): Raw => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Raw) : {});
const arr = (v: unknown): Raw[] => (Array.isArray(v) ? v.map(rec) : []);
const result = (v: unknown): StreakResult | null =>
  v === 'hit' || v === 'miss' || v === 'push' || v === 'void' ? v : null;

const STATUSES: StreakFilterStatus[] = ['pass', 'near', 'fail', 'low_sample', 'fallback', 'off', 'info'];

/**
 * Rates shown to the user come from the counts, not from the API's 3-decimal `rate`
 * (13/23 = 56.52% shows 57%, not the 56% that rounding 0.565 gives).
 */
export const exactRate = (hits: number, games: number, apiRate: number | null): number | null =>
  apiRate == null ? null : games > 0 ? hits / games : apiRate;

/** American odds -> implied probability (the book's price, vig included). */
export const impliedFromPrice = (price: number): number => (price < 0 ? -price / (-price + 100) : 100 / (price + 100));

function normalizeFilter(raw: Raw): StreakFilter {
  const status = STATUSES.includes(raw.status as StreakFilterStatus)
    ? (raw.status as StreakFilterStatus)
    : 'off';
  return {
    key: str(raw.key),
    label: str(raw.label),
    hits: num(raw.hits),
    games: num(raw.games),
    rate: exactRate(num(raw.hits), num(raw.games), numOrNull(raw.rate)),
    min_games: num(raw.min_games),
    status,
    note: strOrNull(raw.note),
  };
}

function normalizePick(raw: Raw): StreakPick {
  const mp = raw.matchup_player ? rec(raw.matchup_player) : null;
  const filters = arr(raw.filters).map(normalizeFilter);
  const price = numOrNull(raw.price);
  // min_rate is one filter's rate: take that filter's exact value. implied_prob follows the price; the edge is their difference.
  const apiMin = numOrNull(raw.min_rate);
  const src = apiMin == null ? -1 : arr(raw.filters).findIndex((f) => numOrNull(f.rate) != null && Math.abs((numOrNull(f.rate) as number) - apiMin) < 1e-6);
  const minRate = src >= 0 ? filters[src].rate : apiMin;
  const implied = price != null ? impliedFromPrice(price) : numOrNull(raw.implied_prob);
  const apiEdge = numOrNull(raw.edge);
  const edge = apiEdge != null && minRate != null && implied != null ? minRate - implied : apiEdge;
  return {
    id: num(raw.id),
    player_id: playerId(raw.player_id),
    player_name: str(raw.player_name),
    team_abbr: str(raw.team_abbr),
    opponent_abbr: str(raw.opponent_abbr),
    is_home: raw.is_home === null ? null : Boolean(raw.is_home),
    event_id: str(raw.event_id),
    matchup: str(raw.matchup),
    tip_time: strOrNull(raw.tip_time),
    market: str(raw.market),
    market_label: str(raw.market_label, str(raw.market)),
    side: raw.side as StreakSide,
    line: num(raw.line),
    price,
    book: strOrNull(raw.book),
    best_price: numOrNull(raw.best_price),
    best_book: strOrNull(raw.best_book),
    current_line: numOrNull(raw.current_line),
    current_price: numOrNull(raw.current_price),
    tier: raw.tier as StreakPick['tier'],
    near_miss_reason: strOrNull(raw.near_miss_reason),
    near_miss_detail: strOrNull(raw.near_miss_detail),
    filters,
    min_rate: minRate,
    implied_prob: implied,
    edge,
    total_games: num(raw.total_games),
    rank: numOrNull(raw.rank),
    matchup_player: mp
      ? { id: numOrNull(mp.id), name: str(mp.name), source: str(mp.source) }
      : null,
    warnings: Array.isArray(raw.warnings) ? raw.warnings.map(String) : [],
    withdrawn_reason: strOrNull(raw.withdrawn_reason),
    result: result(raw.result),
    actual_value: numOrNull(raw.actual_value),
    ...nflPickFields(raw),
  };
}

/** NBA ids are numbers; an NFL GSIS id ("00-0033873") stays a string. */
function playerId(v: unknown): number | string {
  return typeof v === 'string' && v !== '' && !Number.isFinite(Number(v)) ? v : num(v);
}

function normalizeDefense(v: unknown): StreakDefense | null {
  if (!v || typeof v !== 'object' || Array.isArray(v)) return null;
  const d = rec(v);
  const tier = d.tier === 'soft' || d.tier === 'average' || d.tier === 'tough' ? d.tier : null;
  return { abbr: str(d.abbr), tier, rank: numOrNull(d.rank), of: num(d.of, 32), stat_label: str(d.stat_label), value: num(d.value), basis: str(d.basis) };
}

/** Only keys the payload carries, so NBA picks stay byte-identical. */
function nflPickFields(raw: Raw): Partial<StreakPick> {
  const out: Partial<StreakPick> = {};
  if ('position' in raw) out.position = strOrNull(raw.position);
  if ('headshot_url' in raw) out.headshot_url = strOrNull(raw.headshot_url);
  if ('week' in raw) out.week = numOrNull(raw.week);
  if ('game_date' in raw) out.game_date = strOrNull(raw.game_date);
  if ('defense' in raw) out.defense = normalizeDefense(raw.defense);
  return out;
}

function normalizeTierRecord(raw: unknown): StreakTierRecord {
  const r = rec(raw);
  return {
    picks: num(r.picks),
    hits: num(r.hits),
    misses: num(r.misses),
    pushes: num(r.pushes),
    hit_rate: exactRate(num(r.hits), num(r.hits) + num(r.misses), numOrNull(r.hit_rate)),
    units: num(r.units),
    roi: numOrNull(r.roi),
    avg_line_clv: numOrNull(r.avg_line_clv),
  };
}

export function normalizeStreakBoard(raw: unknown): StreakBoard {
  const r = rec(raw);
  const counts = rec(r.counts);
  const record = rec(r.record);
  return {
    date: str(r.date),
    run_at: strOrNull(r.run_at),
    lines_as_of: strOrNull(r.lines_as_of),
    starters: r.starters === null ? null : str(r.starters),
    position_filter_enabled: r.position_filter_enabled !== false,
    counts: { qualified: num(counts.qualified), near_miss: num(counts.near_miss) },
    markets: Array.isArray(r.markets) ? r.markets.map(String) : [],
    games: arr(r.games).map((g) => ({
      event_id: str(g.event_id),
      matchup: str(g.matchup),
      away_abbr: str(g.away_abbr),
      home_abbr: str(g.home_abbr),
      tip_time: strOrNull(g.tip_time),
    })),
    record: r.record && typeof r.record === 'object' && !Array.isArray(r.record)
      ? {
          days: num(record.days, 30),
          qualified: normalizeTierRecord(record.qualified),
          near_miss: normalizeTierRecord(record.near_miss),
        }
      : null,
    // Drop malformed picks (no id/name/market, unknown side or tier) rather than coerce them into fake ones.
    picks: arr(r.picks).filter(isValidPick).map(normalizePick),
    ...nflBoardFields(r),
  };
}

function nflBoardFields(r: Raw): Partial<StreakBoard> {
  const out: Partial<StreakBoard> = {};
  if ('season' in r) out.season = num(r.season);
  if ('week' in r) out.week = num(r.week);
  if ('week_label' in r) out.week_label = str(r.week_label);
  if ('availability' in r) out.availability = r.availability === 'reported' || r.availability === 'report_pending' ? r.availability : null;
  if ('previous_week' in r) {
    const pw = r.previous_week ? rec(r.previous_week) : null;
    out.previous_week = pw ? { season: num(pw.season), week: num(pw.week) } : null;
  }
  if ('weeks' in r) out.weeks = arr(r.weeks).map((w) => ({ season: num(w.season), week: num(w.week), label: str(w.label, `Week ${num(w.week)}`) }));
  return out;
}

function isValidPick(r: Raw): boolean {
  return num(r.id) > 0 && !!str(r.player_name) && !!str(r.market)
    && (r.side === 'over' || r.side === 'under') && (r.tier === 'qualified' || r.tier === 'near_miss' || r.tier === 'none');
}

/** A pick without an id, player and market is a malformed payload, not a pick. */
function validPick(raw: unknown): StreakPick {
  const r = rec(raw);
  const p = normalizePick(r);
  if (!isValidPick(r)) {
    throw new StreakApiError(502, 'Malformed pick payload');
  }
  return p;
}

export function normalizeStreakPick(raw: unknown): StreakPick {
  return validPick(raw);
}

export function normalizeStreakPickDetail(raw: unknown): StreakPickDetail {
  const r = rec(raw);
  return {
    pick: validPick(r.pick),
    game_log: arr(r.game_log).map((g) => ({
      game_id: num(g.game_id),
      date: str(g.date),
      season: str(g.season),
      opponent_abbr: str(g.opponent_abbr),
      is_home: g.is_home === null ? null : Boolean(g.is_home),
      days_rest: numOrNull(g.days_rest),
      minutes: numOrNull(g.minutes),
      ...('week' in g ? { week: numOrNull(g.week) } : {}),
      ...('snap_pct' in g ? { snap_pct: numOrNull(g.snap_pct) } : {}),
      value: num(g.value),
      counted: g.counted !== false,
      excluded_reason: strOrNull(g.excluded_reason),
      result: result(g.result),
      in: Object.fromEntries(
        Object.entries(rec(g.in)).map(([k, v]) => [k, Boolean(v)]),
      ),
    })),
    ladder: arr(r.ladder).map((l) => ({
      offset: num(l.offset),
      line: num(l.line),
      hits: num(l.hits),
      games: num(l.games),
      rate: exactRate(num(l.hits), num(l.games), numOrNull(l.rate)),
      price: numOrNull(l.price),
      book: strOrNull(l.book),
    })),
    matchup_games: arr(r.matchup_games).map((m) => ({
      date: str(m.date),
      opponent_abbr: str(m.opponent_abbr),
      value: num(m.value),
      minutes: numOrNull(m.minutes),
      opponent_player_minutes: numOrNull(m.opponent_player_minutes),
      result: result(m.result),
      ...('season' in m ? { season: str(m.season) } : {}),
      ...('week' in m ? { week: numOrNull(m.week) } : {}),
      ...('snap_pct' in m ? { snap_pct: numOrNull(m.snap_pct) } : {}),
    })),
  };
}

export function normalizeStreakRecord(raw: unknown): StreakRecord {
  const r = rec(raw);
  const tiers = rec(r.tiers);
  return {
    days: num(r.days, 30),
    from: strOrNull(r.from),
    to: strOrNull(r.to),
    tiers: {
      qualified: normalizeTierRecord(tiers.qualified),
      near_miss: normalizeTierRecord(tiers.near_miss),
    },
    by_market: arr(r.by_market).map((m) => ({
      tier: m.tier === 'near_miss' ? 'near_miss' : 'qualified',
      market: str(m.market),
      market_label: str(m.market_label, str(m.market)),
      picks: num(m.picks),
      hits: num(m.hits),
      misses: num(m.misses),
      pushes: num(m.pushes),
      hit_rate: numOrNull(m.hit_rate),
      units: num(m.units),
      roi: numOrNull(m.roi),
    })),
  };
}

export interface StreakBoardParams {
  date?: string;
  /** Week leagues (NFL): season + week replace `date`. */
  season?: number;
  week?: number;
  tier?: StreakTier | 'all';
  market?: string;
  side?: StreakSide;
  minPrice?: number;
}

export function streakBoardQuery(params: StreakBoardParams = {}): string {
  const q = new URLSearchParams();
  if (params.date) q.set('date', params.date);
  if (params.season != null) q.set('season', String(params.season));
  if (params.week != null) q.set('week', String(params.week));
  if (params.tier) q.set('tier', params.tier);
  if (params.market) q.set('market', params.market);
  if (params.side) q.set('side', params.side);
  if (params.minPrice != null && Number.isFinite(params.minPrice)) {
    q.set('min_price', String(params.minPrice));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
}

async function getJson(path: string): Promise<unknown> {
  const res = await apiRequest(path, { cache: 'no-store' });
  if (!res.ok) {
    let detail = '';
    try {
      const body = await res.json();
      const d = body?.detail;
      detail = typeof d === 'string' ? d : d != null ? JSON.stringify(d) : '';
    } catch {
      /* non-JSON error body */
    }
    throw new StreakApiError(res.status, detail || res.statusText || `HTTP ${res.status}`);
  }
  return res.json();
}

export const NBA_STREAKS_API = '/api/v1/nba/streaks';

export async function fetchStreakBoard(params: StreakBoardParams = {}, apiBase: string = NBA_STREAKS_API): Promise<StreakBoard> {
  return normalizeStreakBoard(await getJson(`${apiBase}${streakBoardQuery(params)}`));
}

export async function fetchStreakPick(id: number, apiBase: string = NBA_STREAKS_API): Promise<StreakPickDetail> {
  return normalizeStreakPickDetail(await getJson(`${apiBase}/${encodeURIComponent(String(id))}`));
}

export async function fetchStreakRecord(days = 30, apiBase: string = NBA_STREAKS_API): Promise<StreakRecord> {
  return normalizeStreakRecord(await getJson(`${apiBase}/record?days=${encodeURIComponent(String(days))}`));
}
