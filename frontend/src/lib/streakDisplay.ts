import type { StreakFilter, StreakPick } from '@/lib/api/streaks';
import { bookName } from '@/lib/pickQuote';

const TRUTHY_ENV = new Set(['1', 'true', 'all']);

/** Client gate for the Streak Finder link (`NEXT_PUBLIC_NBA_STREAK_FINDER_UI`). Default off. */
export function isStreakFinderUiEnabled(
  value: string | undefined = process.env.NEXT_PUBLIC_NBA_STREAK_FINDER_UI,
): boolean {
  return TRUTHY_ENV.has((value ?? '').trim().toLowerCase());
}

/** Qualifying bar and the "near" floor for a filter's hit rate. */
export const PASS_RATE = 0.9;
export const NEAR_RATE = 0.8;

export type RateTone = 'pass' | 'near' | 'neutral';
export function rateTone(rate: number | null | undefined): RateTone {
  if (rate == null || !Number.isFinite(rate)) return 'neutral';
  if (rate >= PASS_RATE) return 'pass';
  if (rate >= NEAR_RATE) return 'near';
  return 'neutral';
}

export function fmtRate(rate: number | null | undefined): string {
  return rate == null || !Number.isFinite(rate) ? '—' : `${Math.round(rate * 100)}%`;
}

export type FilterChipTone = 'pass' | 'near' | 'fail' | 'low' | 'fallback' | 'off' | 'info';
export interface FilterChip {
  tone: FilterChipTone;
  label: string;
  /** Value line shown in the chip: "93%" (low sample keeps its rate), "vs team" (fallback), "—" (off). */
  value: string;
  /** Plain hit-rate text ("93%" or "—"), whatever the chip shows. */
  rateText: string;
  sample: string;
  ariaLabel: string;
  title: string;
  icon?: string;
}

const TONE: Record<string, FilterChipTone> = {
  pass: 'pass', near: 'near', fail: 'fail', low_sample: 'low', fallback: 'fallback', off: 'off', info: 'info',
};
const ICON: Partial<Record<FilterChipTone, string>> = { pass: '✓', near: '≈', fail: '✕', low: '…', fallback: '↔', off: '–' };
const VERDICT: Record<FilterChipTone, string> = {
  pass: 'passes', near: 'just short of the bar', fail: 'fails', low: 'too few games to count',
  fallback: 'computed against the whole team', off: 'not available', info: 'for information only',
};

export function filterChip(f: StreakFilter): FilterChip {
  const tone = TONE[f.status] ?? 'off';
  const off = tone === 'off' || f.rate == null;
  const rateText = off ? '—' : fmtRate(f.rate);
  const value = tone === 'fallback' ? 'vs team' : rateText;
  const base = f.games > 0 ? `${f.hits}/${f.games}` : '—';
  const sample = tone === 'low' && f.games > 0 ? `${base} · min ${f.min_games}` : base;
  const label = f.label;
  const sampleText = f.games > 0 ? `, ${f.hits} of ${f.games} games` : ', no games';
  const verdict = VERDICT[tone];
  const note = f.note && tone !== 'fallback' ? ` (${f.note})` : '';
  const lowText = tone === 'low' ? `: ${f.games} of ${f.min_games} needed` : '';
  const ariaLabel = off
    ? `${f.label} ${verdict}${note}`
    : `${f.label} ${rateText}${sampleText}, ${verdict}${lowText}${note}`;
  const title = off ? `${f.label}: ${verdict}` : `${f.label} ${rateText} · ${base} games · ${verdict}${lowText}${note}`;
  return { tone, label, value, rateText, sample, ariaLabel, title, icon: ICON[tone] };
}

const MARKET_SHORT: Record<string, string> = {
  points: 'PTS', rebounds: 'REB', assists: 'AST', three_pt_made: '3PM', pra: 'PRA', steals: 'STL', blocks: 'BLK',
};

/** "PTS Over 24.5". */
export function propLabel(pick: Pick<StreakPick, 'market' | 'market_label' | 'side' | 'line'>): string {
  const label = pick.market_label || MARKET_SHORT[pick.market] || pick.market.toUpperCase();
  return `${label} ${pick.side === 'under' ? 'Under' : 'Over'} ${pick.line}`;
}

/** Why a near miss missed, in the pick's own words. */
export function nearMissText(pick: Pick<StreakPick, 'near_miss_detail' | 'near_miss_reason'>): string {
  if (pick.near_miss_detail) return pick.near_miss_detail;
  if (pick.near_miss_reason === 'low_sample') return 'Too few games';
  if (pick.near_miss_reason === 'rate_short') return 'Hit rate just short';
  return '';
}

const WARNINGS: Record<string, string> = {
  questionable: 'Questionable — status may change before tip',
  doubtful: 'Doubtful — likely to miss the game',
  minutes_restriction: 'Minutes restriction expected',
  early_season: 'Early season — small sample',
};
export function warningText(code: string): string {
  return WARNINGS[code] ?? code.replace(/_/g, ' ');
}

const WITHDRAWN: Record<string, string> = {
  line_moved: 'Line moved',
  ruled_out: 'Ruled out',
  no_line: 'No line available',
  no_longer_qualifies: 'No longer qualifies',
  postponed: 'Game postponed',
};
export function withdrawnText(code: string): string {
  return WITHDRAWN[code] ?? code.replace(/_/g, ' ');
}

export function bookLabel(book: string | null | undefined): string {
  const raw = String(book ?? '').trim();
  if (!raw) return '';
  const name = bookName(raw) ?? raw;
  // Unmapped keys ("caesars") come back as-is: capitalise them.
  return name === raw ? name.charAt(0).toUpperCase() + name.slice(1) : name;
}

/** Edge is a rate difference, so it reads in percentage points: 0.306 -> "+30.6 pts". */
export function fmtEdge(edge: number | null | undefined): string {
  if (edge == null || !Number.isFinite(edge)) return '';
  const pts = Math.round(edge * 1000) / 10;
  return `${pts >= 0 ? '+' : '−'}${Math.abs(pts).toFixed(1)} pts`;
}
export const EDGE_TITLE = 'Edge: weakest filter hit rate minus implied probability at the posted price';

/** "Sat Nov 29" for an ISO date (no timezone shift). */
export function fmtWeekdayDate(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC' }).replace(',', '');
}

/** "Jan 14 '26" for an ISO date (no timezone shift). */
export function fmtShortDate(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  const mon = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(m[2]) - 1];
  return mon ? `${mon} ${Number(m[3])} '${m[1].slice(2)}` : iso;
}

export const RESULT_TEXT = { hit: 'Hit', miss: 'Miss', push: 'Push' } as const;

/** Money line "+5.0u" / "−1.2u" with the sign as text. */
export function fmtSigned(n: number, suffix: string, digits = 1): string {
  return `${n >= 0 ? '+' : '−'}${Math.abs(n).toFixed(digits)}${suffix}`;
}
