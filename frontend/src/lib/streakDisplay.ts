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
  value: string;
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
  const value = off ? '—' : fmtRate(f.rate);
  const sample = f.games > 0 ? `${f.hits}/${f.games}` : '—';
  const label = tone === 'fallback' ? `${f.label} · vs team` : f.label;
  const sampleText = f.games > 0 ? `, ${f.hits} of ${f.games} games` : ', no games';
  const verdict = VERDICT[tone];
  const note = f.note && tone !== 'fallback' ? ` (${f.note})` : '';
  const ariaLabel = off
    ? `${f.label} ${verdict}${note}`
    : `${f.label} ${value}${sampleText}, ${verdict}${note}`;
  const title = off ? `${f.label}: ${verdict}` : `${f.label} ${value} · ${sample} games · ${verdict}${note}`;
  return { tone, label, value, sample, ariaLabel, title, icon: ICON[tone] };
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
  return bookName(book) ?? '';
}
