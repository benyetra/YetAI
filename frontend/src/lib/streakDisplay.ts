import type { StreakDefense, StreakFilter, StreakPick } from '@/lib/api/streaks';
import { parseApiTimestamp } from '@/lib/formatting';
import { bookName } from '@/lib/pickQuote';
import { fmtOdds } from '@/lib/yetai-format';

const TRUTHY_ENV = new Set(['1', 'true', 'all']);

/** Client gate for the Streak Finder link (`NEXT_PUBLIC_NBA_STREAK_FINDER_UI`). Default off. */
export function isStreakFinderUiEnabled(
  value: string | undefined = process.env.NEXT_PUBLIC_NBA_STREAK_FINDER_UI,
): boolean {
  return TRUTHY_ENV.has((value ?? '').trim().toLowerCase());
}

/** Client gate for the NFL Streak Finder link (`NEXT_PUBLIC_NFL_STREAK_FINDER_UI`). Default off. */
export function isNflStreakFinderUiEnabled(
  value: string | undefined = process.env.NEXT_PUBLIC_NFL_STREAK_FINDER_UI,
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
  /** Low-sample chip: the visible sample line carries a dotted underline; "min N" lives in title and aria. */
  marked: boolean;
  ariaLabel: string;
  title: string;
  icon?: string;
}

const TONE: Record<string, FilterChipTone> = {
  pass: 'pass', near: 'near', fail: 'fail', low_sample: 'low', fallback: 'fallback', off: 'off', info: 'info',
};
// low gets its glyph in the chip corner (CSS), fallback a "·team" tag on the label: neither is inline in the value line.
const ICON: Partial<Record<FilterChipTone, string>> = { pass: '✓', near: '≈', fail: '✕', off: '–' };
const VERDICT: Record<FilterChipTone, string> = {
  pass: 'passes', near: 'just short of the bar', fail: 'fails', low: 'too few games to count',
  fallback: 'computed against the whole team (vs team), not the starter', off: 'not available', info: 'for information only',
};

/** 28 -> "28th". */
export function ordinal(n: number): string {
  const v = n % 100;
  return `${n}${v >= 11 && v <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th'}`;
}

/** Def chip detail: "vs soft pass D · PHI 28th of 32 · 251.3 pass yds allowed/g · 2026 to date". Parts a null `defense` lacks are omitted. */
export function defenseText(note: string | null, defense: StreakDefense | null | undefined): string {
  if (!defense) return note ?? '';
  // The API note repeats the rank in parentheses ("vs soft pass D (PHI 28th)"): keep only the tier phrase.
  const tier = (note ?? '').replace(/\s*\([^)]*\)\s*$/, '');
  return [tier, defense.rank == null ? '' : `${defense.abbr} ${ordinal(defense.rank)} of ${defense.of}`, `${defense.value} ${defense.stat_label}`, defense.basis].filter(Boolean).join(' · ');
}

/** "Sun 1:00 PM ET" (kickoff day + time in Eastern); "—" when unknown. */
export function fmtKickoff(iso: string | null | undefined): string {
  const d = parseApiTimestamp(iso);
  if (!d) return '—';
  const f = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', ...o }).format(d);
  return `${f({ weekday: 'short' })} ${f({ hour: 'numeric', minute: '2-digit', hour12: true })} ET`;
}

/** Venue filter switched off for a game with no home side (`is_home: null`): a neutral site. */
export const isNeutralVenue = (f: StreakFilter, isHome?: boolean | null): boolean => f.key === 'venue' && f.status === 'off' && isHome === null;

export function filterChip(f: StreakFilter, defense?: StreakDefense | null, isHome?: boolean | null): FilterChip {
  const tone = TONE[f.status] ?? 'off';
  const off = tone === 'off' || f.rate == null;
  const rateText = off ? '—' : fmtRate(f.rate);
  const value = rateText;
  const base = f.games > 0 ? `${f.hits}/${f.games}` : '—';
  const neutral = isNeutralVenue(f, isHome);
  const sample = neutral ? 'neutral' : base;
  const label = tone === 'fallback' ? `${f.label}·team` : f.label;
  const sampleText = f.games > 0 ? `, ${f.hits} of ${f.games} games` : ', no games';
  const verdict = VERDICT[tone];
  const noteText = f.key === 'position' && defense ? defenseText(f.note, defense) : f.note;
  const note = noteText && tone !== 'fallback' ? ` (${noteText})` : '';
  // An off chip keeps its reason only when the API gives one for a filter that is off by design (venue: "neutral site").
  const offNote = neutral ? ` (${f.note || 'neutral site'})` : f.key === 'venue' && f.note ? ` (${f.note})` : '';
  const lowText = tone === 'low' ? `: ${f.games} of ${f.min_games} needed (min ${f.min_games})` : '';
  const ariaLabel = off
    ? `${f.label} ${verdict}${offNote}`
    : `${f.label} ${rateText}${sampleText}, ${verdict}${lowText}${note}`;
  const title = off ? `${f.label}: ${verdict}${offNote}` : `${f.label} ${rateText} · ${base} games · ${verdict}${lowText}${note}`;
  return { tone, label, value, rateText, sample, marked: tone === 'low' && f.games > 0, ariaLabel, title, icon: ICON[tone] };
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
export function nearMissText(pick: Pick<StreakPick, 'near_miss_detail' | 'near_miss_reason'> & { filters?: StreakPick['filters'] }, explainLowSample = false): string {
  if (pick.near_miss_detail) {
    const low = explainLowSample && pick.near_miss_reason === 'low_sample' ? pick.filters?.find((f) => f.status === 'low_sample') : undefined;
    return low ? `${pick.near_miss_detail}: below the ${low.min_games}-game minimum` : pick.near_miss_detail;
  }
  if (pick.near_miss_reason === 'low_sample') return 'Too few games';
  if (pick.near_miss_reason === 'rate_short') return 'Hit rate just short';
  return '';
}

const WARNINGS: Record<string, string> = {
  questionable: 'Questionable — status may change before tip',
  doubtful: 'Doubtful — likely to miss the game',
  minutes_restriction: 'Minutes restriction expected',
  early_season: 'Early season — small sample',
  did_not_practice: 'Did not practice (latest report)',
};
export function warningText(code: string, kickoffWord = 'tip'): string {
  // Unknown codes still read as words ("limited practice", as NBA always has), never as a raw key.
  const text = WARNINGS[code] ?? (code.replace(/_/g, ' ').trim() || 'Availability note');
  return text.replace(' before tip', ` before ${kickoffWord}`);
}

const WITHDRAWN: Record<string, string> = {
  line_moved: 'Line moved',
  ruled_out: 'Ruled out',
  no_line: 'No line available',
  no_longer_qualifies: 'No longer qualifies',
  postponed: 'Game postponed',
  stale_history: 'Box score history is out of date',
};
/** Known reason in words; anything else is just "Withdrawn", never a raw key. */
export function withdrawnText(code: string): string {
  return WITHDRAWN[code] ?? 'Withdrawn';
}
/** "Withdrawn · Line moved", or plain "Withdrawn" for an unknown reason. */
export function withdrawnBanner(code: string): string {
  const t = withdrawnText(code);
  return t === 'Withdrawn' ? t : `Withdrawn · ${t}`;
}

export interface MovedLine {
  /** line: the published line is no longer on offer (not bettable). price: same line, new price. */
  kind: 'line' | 'price';
  /** "Line moved 25.5 → 26.5 (-105)" or "now -105". */
  text: string;
}
/** Moved line or price vs what was published; null when nothing moved. */
export function movedLine(
  pick: Pick<StreakPick, 'line' | 'price' | 'current_line' | 'current_price'>,
): MovedLine | null {
  const lineMoved = pick.current_line != null && pick.current_line !== pick.line;
  const priceMoved = pick.current_price != null && pick.current_price !== pick.price;
  if (lineMoved) {
    return { kind: 'line', text: `Line moved ${pick.line} → ${pick.current_line}${pick.current_price != null ? ` (${fmtOdds(pick.current_price)})` : ''}` };
  }
  if (priceMoved) return { kind: 'price', text: `now ${fmtOdds(pick.current_price as number)}` };
  return null;
}

export function bookLabel(book: string | null | undefined): string {
  const raw = String(book ?? '').trim();
  if (!raw) return '';
  const name = bookName(raw) ?? raw;
  // Unmapped keys ("caesars") come back as-is: capitalise them.
  return name === raw ? name.charAt(0).toUpperCase() + name.slice(1) : name;
}

/** Edge is a rate difference shown as a percentage: 0.306 -> "+30.6%". */
export function fmtEdge(edge: number | null | undefined): string {
  if (edge == null || !Number.isFinite(edge)) return '';
  const pts = Math.round(edge * 1000) / 10;
  return `${pts >= 0 ? '+' : '−'}${Math.abs(pts).toFixed(1)}%`;
}
/** Row second line: "90% hit · 58% implied" (what the edge is made of). Empty when there is no edge. */
export function edgeBreakdown(pick: Pick<StreakPick, 'edge' | 'min_rate' | 'implied_prob'>): string {
  if (pick.edge == null || pick.min_rate == null || pick.implied_prob == null) return '';
  return `${fmtRate(pick.min_rate)} hit · ${fmtRate(pick.implied_prob)} implied`;
}
/** The filter with the lowest hit rate among the five (the one `min_rate` comes from). */
export function weakestFilter(pick: Pick<StreakPick, 'filters' | 'min_rate'>): StreakFilter | null {
  const live = pick.filters.filter((f) => f.rate != null && f.games > 0 && f.status !== 'off');
  if (!live.length) return null;
  const hit = pick.min_rate != null ? live.find((f) => Math.abs((f.rate as number) - (pick.min_rate as number)) < 1e-6) : undefined;
  return hit ?? live.reduce((lo, f) => ((f.rate as number) < (lo.rate as number) ? f : lo));
}
/** Card sentence: "Lowest: Away 9/10 (90%) vs 52% implied by -110 (edge +37.6%)". */
export function edgeSentence(pick: Pick<StreakPick, 'edge' | 'min_rate' | 'implied_prob' | 'price' | 'filters'>): string {
  if (pick.edge == null || pick.min_rate == null || pick.implied_prob == null) return '';
  const by = pick.price != null ? ` implied by ${fmtOdds(pick.price)}` : ' implied';
  const w = weakestFilter(pick);
  const who = w ? `${w.label} ${w.hits}/${w.games} (${fmtRate(pick.min_rate)})` : fmtRate(pick.min_rate);
  return `Lowest: ${who} vs ${fmtRate(pick.implied_prob)}${by} (edge ${fmtEdge(pick.edge)})`;
}
/** Withdrawn card: the edge is not shown, and why. */
export function edgeWithheld(pick: Pick<StreakPick, 'withdrawn_reason' | 'line' | 'current_line'>): string {
  const why = pick.current_line != null && pick.current_line !== pick.line
    ? `line now ${pick.current_line}`
    : withdrawnText(pick.withdrawn_reason ?? '');
  return `Edge not shown: pick withdrawn (${why})`;
}
export const EDGE_NOTE = 'Past hit rates tend to fall back toward average; this is a filter, not a probability.';
export const EDGE_TITLE = 'Hit rate minus implied probability; not expected value';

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

export const RESULT_TEXT = { hit: 'Hit', miss: 'Miss', push: 'Push', void: 'Void' } as const;

/** "Hit · 12", with " · as published" when the pick was withdrawn but graded at its published line. */
export function resultText(pick: Pick<StreakPick, 'result' | 'actual_value' | 'withdrawn_reason'>): string {
  if (!pick.result) return '';
  const val = pick.actual_value != null && pick.result !== 'void' ? ` · ${pick.actual_value}` : '';
  const pub = pick.withdrawn_reason && pick.result !== 'void' ? ' · as published' : '';
  return `${RESULT_TEXT[pick.result]}${val}${pub}`;
}

/** Money line "+5.0u" / "−1.2u" with the sign as text. */
export function fmtSigned(n: number, suffix: string, digits = 1): string {
  return `${n >= 0 ? '+' : '−'}${Math.abs(n).toFixed(digits)}${suffix}`;
}
