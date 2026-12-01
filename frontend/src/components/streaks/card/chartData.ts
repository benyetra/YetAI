import type { StreakGameLogEntry, StreakLadderStep, StreakPick, StreakResult } from '@/lib/api/streaks';
import { fmtOdds } from '@/lib/yetai-format';
import { bookLabel, fmtRate, fmtShortDate, rateTone, type RateTone } from '@/lib/streakDisplay';

export type SeasonFilterKey = 'all' | 'position' | 'venue' | 'rest' | 'l10';

export interface GameRow {
  key: string;
  /** Short x tick, e.g. "MIA". */
  tick: string;
  /** Second tick line, e.g. "11/2". */
  date: string;
  /** NFL only: week tick "W7"; replaces the date on the season-log axis. */
  wk: string | null;
  opponent: string;
  value: number;
  result: StreakResult | null;
  excluded: boolean;
  minutes: number | null;
  home: boolean;
  /** "2026-27"; used for boundaries and year-bearing ticks when more than one season is shown. */
  season: string;
  /** Push or under-minutes game shown in the chart but not counted by the filter. */
  notCounted: boolean;
  underMin: boolean;
  isPush: boolean;
  /** Season log only: false when a toggle is on and this game is not behind it. */
  highlighted: boolean;
  /** Screen-reader / readout text, e.g. "11/2 vs MIA: 31 — hit (36 min)". */
  text: string;
}

function mdate(iso: string): string {
  const [, m, d] = iso.split('-');
  return m && d ? `${Number(m)}/${Number(d)}` : iso;
}

function toRow(g: StreakGameLogEntry, highlighted = true): GameRow {
  const where = g.is_home ? 'vs' : '@';
  const under = g.excluded_reason === 'under_minutes' || g.excluded_reason === 'under_snaps';
  const excluded = under || !g.counted;
  const res = g.excluded_reason === 'under_minutes' ? 'under 10 min, not counted' : g.excluded_reason === 'under_snaps' ? 'under 25% snaps, not counted' : excluded ? 'not counted' : g.result === 'push' ? 'push, not counted' : (g.result ?? 'no result');
  const wk = g.week != null ? `W${g.week}` : null;
  const min = g.minutes != null ? ` (${Math.round(g.minutes)} min)` : g.snap_pct != null ? ` (${Math.round(g.snap_pct * 100)}% snaps)` : '';
  return {
    key: `${g.game_id}`,
    tick: g.opponent_abbr,
    date: mdate(g.date),
    wk,
    opponent: g.opponent_abbr,
    value: g.value,
    result: g.result,
    excluded,
    season: g.season,
    notCounted: excluded || g.result === 'push',
    underMin: under,
    isPush: g.result === 'push',
    minutes: g.minutes,
    home: g.is_home,
    highlighted,
    text: `${wk ?? mdate(g.date)} ${where} ${g.opponent_abbr}: ${g.value} — ${res}${min}`,
  };
}

/** Season of the newest game: the pick's current season. */
export function currentSeason(log: StreakGameLogEntry[]): string {
  return log.reduce((best, g) => (g.date > best.date ? g : best), log[0] ?? { date: '', season: '' } as StreakGameLogEntry).season;
}

/** Add the year to dates (ticks and readout) once more than one season is on screen. */
function withYears(rows: GameRow[], log: StreakGameLogEntry[]): GameRow[] {
  if (new Set(rows.map((r) => r.season)).size < 2) return rows;
  const byKey = new Map(log.map((g) => [String(g.game_id), g]));
  return rows.map((r) => {
    const g = byKey.get(r.key);
    if (!g) return r;
    const d = fmtShortDate(g.date);
    return { ...r, date: d, text: g.week != null ? r.text.replace(`W${g.week}`, `${g.season} W${g.week}`) : r.text.replace(mdate(g.date), d) };
  });
}

/**
 * The games behind the L10 filter (`in.l10`), plus pushes / under-minutes games lying between the first and last of them
 * (drawn but marked "not counted"). Logs without `in.l10` flags fall back to the last 10 counted games.
 */
export function last10Rows(log: StreakGameLogEntry[]): GameRow[] {
  const idx = log.map((g, i) => (g.in?.l10 === true ? i : -1)).filter((i) => i >= 0);
  if (!idx.length) return withYears(log.filter((g) => g.counted).slice(-10).map((g) => toRow(g)), log);
  const [first, last] = [idx[0], idx[idx.length - 1]];
  const rows = log
    .slice(first, last + 1)
    .filter((g) => g.in?.l10 === true || g.result === 'push' || g.excluded_reason === 'under_minutes' || g.excluded_reason === 'under_snaps' || !g.counted)
    .map((g) => toRow(g));
  return withYears(rows, log);
}

/** Season name boundaries in a row list: index of each row whose season differs from the previous one. */
export function seasonBoundaries(rows: GameRow[]): { index: number; from: string; to: string }[] {
  const out: { index: number; from: string; to: string }[] = [];
  rows.forEach((r, i) => { if (i > 0 && r.season !== rows[i - 1].season) out.push({ index: i, from: rows[i - 1].season, to: r.season }); });
  return out;
}

export interface SeasonFilterOption {
  key: SeasonFilterKey; label: string;
  /** Counted games (no pushes, no under-10-minute games) behind exactly what this pill highlights. */
  count: number;
  /** Seasons those games span; more than one is said on the pill ("· 3 szn"). */
  seasons: number;
}

const shortName = (n: string) => {
  const parts = n.trim().split(/\s+/);
  return parts.length > 1 ? `${parts[0][0]}. ${parts.slice(1).join(' ')}` : n;
};

/** Toggle options named after this pick's own filters ("vs J. Brunson", "Away", "Rested"), each counting the counted games it highlights. */
export function seasonFilterOptions(pick: Pick<StreakPick, 'filters' | 'matchup_player'> & { opponent_abbr?: string }, log: StreakGameLogEntry[]): SeasonFilterOption[] {
  const opponentAbbr = pick.opponent_abbr;
  const f = (key: string) => pick.filters.find((x) => x.key === key);
  const pos = f('position');
  // A fallback position filter ("vs team") highlights games against the team, so the toggle says so.
  const fallback = pos?.note === 'vs team';
  const vs = fallback ? (opponentAbbr ? `vs ${opponentAbbr} (team)` : 'vs team')
    : pos?.note ? pos.note : pick.matchup_player ? `vs ${shortName(pick.matchup_player.name)}` : 'vs starter';
  const stat = (key: SeasonFilterKey) => {
    const hl = seasonRows(log, key).filter((r) => r.highlighted && !r.notCounted);
    return { count: hl.length, seasons: new Set(hl.map((r) => r.season)).size };
  };
  const opt = (key: SeasonFilterKey, label: string): SeasonFilterOption => ({ key, label, ...stat(key) });
  return [
    opt('all', 'All'),
    opt('position', vs),
    opt('venue', f('venue')?.label ?? 'Home/Away'),
    opt('rest', f('rest')?.label ?? 'Rested'),
    opt('l10', f('l10')?.label ?? 'L10'),
  ];
}

/** "20 games · 18 counted · 2 under 10 min · 1 push": what is drawn and what the filters count (zero parts omitted). */
export function seasonSummary(rows: GameRow[], underLabel = 'under 10 min'): string {
  const under = rows.filter((r) => r.underMin).length;
  const push = rows.filter((r) => r.isPush && !r.excluded).length;
  const other = rows.filter((r) => r.excluded && !r.underMin).length;
  return [
    `${rows.length} games`,
    `${rows.filter((r) => !r.notCounted).length} counted`,
    under ? `${under} ${underLabel}` : '',
    push ? `${push} ${push === 1 ? 'push' : 'pushes'}` : '',
    other ? `${other} not counted` : '',
  ].filter(Boolean).join(' · ');
}

/**
 * Current season only by default. A toggle brings in the earlier-season games behind that filter (the current
 * season's other games stay, dimmed). More than one season on screen puts the year in ticks and readouts.
 */
export function seasonRows(log: StreakGameLogEntry[], filter: SeasonFilterKey): GameRow[] {
  const cur = currentSeason(log);
  const rows = log
    .filter((g) => g.season === cur || (filter !== 'all' && g.in?.[filter] === true))
    .map((g) => toRow(g, filter === 'all' ? true : g.in?.[filter] === true));
  return withYears(rows, log);
}

export function highlightCount(rows: GameRow[]): number {
  return rows.filter((r) => r.highlighted && !r.notCounted).length;
}

export interface LadderRow {
  key: string;
  label: string;
  line: number;
  /** null when no games at that line (shown as "—", never 0%). */
  rate: number | null;
  tone: RateTone;
  today: boolean;
  price: string | null;
  /** Price without the book ("-140"), and the book on its own, for the stacked label under each bar. */
  priceOnly: string | null;
  bookText: string | null;
  sample: string;
  text: string;
}

/** Anytime-TD rungs read "1+ TD" / "2+ TDs" (line 0.5 / 1.5); other markets show the line itself. */
export const ladderLabel = (line: number, market?: string): string => {
  if (market !== 'anytime_td') return String(line);
  const n = Math.ceil(line);
  return `${n}+ ${n === 1 ? 'TD' : 'TDs'}`;
};

export function ladderRows(ladder: StreakLadderStep[], market?: string): LadderRow[] {
  return [...ladder]
    .sort((a, b) => a.offset - b.offset)
    .map((s) => {
      const rate = s.rate;
      const price = s.price != null ? `${fmtOdds(s.price)}${s.book ? ` ${bookLabel(s.book)}` : ''}` : null;
      const sample = `${s.hits}/${s.games}`;
      return {
        key: `${s.offset}`,
        label: ladderLabel(s.line, market),
        line: s.line,
        rate,
        tone: rateTone(s.rate),
        today: s.offset === 0,
        price,
        priceOnly: s.price != null ? fmtOdds(s.price) : null,
        bookText: s.price != null && s.book ? bookLabel(s.book) : null,
        sample,
        text: `${market === 'anytime_td' ? ladderLabel(s.line, market) : `Line ${s.line}`}${s.offset === 0 ? ' (today)' : ''}: ${fmtRate(rate)} · ${sample}${price ? ` · ${price}` : ' · no price'}`,
      };
    });
}

/** Tallest bar a zero still shows: bars draw at least this many px so a 0 is visible (exact value stays in the readout). */
export const MIN_BAR_PX = 6;

export const BAR_FILL: Record<'hit' | 'miss' | 'push' | 'void' | 'none', string> = {
  hit: 'var(--accent)',
  miss: 'var(--text-4)',
  push: 'var(--text-2)',
  void: 'var(--surface-3)',
  none: 'var(--surface-3)',
};

export function barFill(r: Pick<GameRow, 'result'>): string {
  return BAR_FILL[r.result ?? 'none'];
}

export const TONE_FILL: Record<RateTone, string> = {
  pass: 'var(--win)',
  near: 'var(--warn)',
  neutral: 'var(--text-3)',
};

const ordinal = (n: number) => `${n}${[11, 12, 13].includes(n % 100) ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th'}`;

/** Card header defense-tier line: the Def filter's tier note plus the defense object ("vs soft pass D · PHI 28th of 32 · 251.3 pass yds allowed/g · 2026 to date"). */
export function defenseLine(pick: Pick<StreakPick, 'filters' | 'defense'>): string {
  const d = pick.defense;
  if (!d) return '';
  const note = pick.filters.find((f) => f.key === 'position')?.note?.replace(/\s*\([^)]*\)\s*$/, '') ?? '';
  return [note, `${d.abbr} ${ordinal(d.rank)} of ${d.of}`, `${d.value} ${d.stat_label}`, d.basis].filter(Boolean).join(' · ');
}

/** Anytime-TD Last 10 title: bars are TDs scored, so the count is "scored in" and no line is named. */
export const tdTitle = (hits: number, games: number): string => `Last ${games} · scored in ${hits} of ${games}`;
