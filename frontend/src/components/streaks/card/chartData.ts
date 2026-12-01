import type { StreakGameLogEntry, StreakLadderStep, StreakPick, StreakResult } from '@/lib/api/streaks';
import { fmtOdds } from '@/lib/yetai-format';
import { bookLabel, fmtRate, rateTone, type RateTone } from '@/lib/streakDisplay';

export type SeasonFilterKey = 'all' | 'position' | 'venue' | 'rest' | 'l10';

export interface GameRow {
  key: string;
  /** Short x tick, e.g. "MIA". */
  tick: string;
  /** Second tick line, e.g. "11/2". */
  date: string;
  opponent: string;
  value: number;
  result: StreakResult | null;
  excluded: boolean;
  minutes: number | null;
  home: boolean;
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
  const res = g.excluded_reason === 'under_minutes' ? 'under 10 min, not counted' : (g.result ?? 'no result');
  const min = g.minutes != null ? ` (${Math.round(g.minutes)} min)` : '';
  return {
    key: `${g.game_id}`,
    tick: g.opponent_abbr,
    date: mdate(g.date),
    opponent: g.opponent_abbr,
    value: g.value,
    result: g.result,
    excluded: g.excluded_reason === 'under_minutes' || !g.counted,
    minutes: g.minutes,
    home: g.is_home,
    highlighted,
    text: `${mdate(g.date)} ${where} ${g.opponent_abbr}: ${g.value} — ${res}${min}`,
  };
}

/** Last 10 counted games (the log may include borrowed games from last season, so take from the end). */
export function last10Rows(log: StreakGameLogEntry[]): GameRow[] {
  return log.filter((g) => g.counted).slice(-10).map((g) => toRow(g));
}

export interface SeasonFilterOption { key: SeasonFilterKey; label: string; count: number }

const shortName = (n: string) => {
  const parts = n.trim().split(/\s+/);
  return parts.length > 1 ? `${parts[0][0]}. ${parts.slice(1).join(' ')}` : n;
};

/** Toggle options named after this pick's own filters ("vs J. Brunson", "Away", "Rested"), each with its game count. */
export function seasonFilterOptions(pick: Pick<StreakPick, 'filters' | 'matchup_player'>, log: StreakGameLogEntry[]): SeasonFilterOption[] {
  const counted = log.filter((g) => g.counted);
  const f = (key: string) => pick.filters.find((x) => x.key === key);
  const count = (key: string) => counted.filter((g) => g.in?.[key] === true).length;
  const pos = f('position');
  const vs = pos?.note && pos.note !== 'vs team' ? pos.note : pick.matchup_player ? `vs ${shortName(pick.matchup_player.name)}` : 'vs starter';
  return [
    { key: 'all', label: 'All', count: counted.length },
    { key: 'position', label: vs, count: count('position') },
    { key: 'venue', label: f('venue')?.label ?? 'Home/Away', count: count('venue') },
    { key: 'rest', label: f('rest')?.label ?? 'Rested', count: count('rest') },
    { key: 'l10', label: f('l10')?.label ?? 'L10', count: count('l10') },
  ];
}

/** Every game as a bar; the active toggle highlights games behind that filter and dims the rest. */
export function seasonRows(log: StreakGameLogEntry[], filter: SeasonFilterKey): GameRow[] {
  return log.map((g) => toRow(g, filter === 'all' ? true : g.in?.[filter] === true));
}

export function highlightCount(rows: GameRow[]): number {
  return rows.filter((r) => r.highlighted && !r.excluded).length;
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

export function ladderRows(ladder: StreakLadderStep[]): LadderRow[] {
  return [...ladder]
    .sort((a, b) => a.offset - b.offset)
    .map((s) => {
      const rate = s.rate;
      const price = s.price != null ? `${fmtOdds(s.price)}${s.book ? ` ${bookLabel(s.book)}` : ''}` : null;
      const sample = `${s.hits}/${s.games}`;
      return {
        key: `${s.offset}`,
        label: String(s.line),
        line: s.line,
        rate,
        tone: rateTone(s.rate),
        today: s.offset === 0,
        price,
        priceOnly: s.price != null ? fmtOdds(s.price) : null,
        bookText: s.price != null && s.book ? bookLabel(s.book) : null,
        sample,
        text: `Line ${s.line}${s.offset === 0 ? ' (today)' : ''}: ${fmtRate(rate)} · ${sample}${price ? ` · ${price}` : ' · no price'}`,
      };
    });
}

export const BAR_FILL: Record<'hit' | 'miss' | 'push' | 'none', string> = {
  hit: 'var(--accent)',
  miss: 'var(--text-4)',
  push: 'var(--text-2)',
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
