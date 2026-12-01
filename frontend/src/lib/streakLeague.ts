import { createElement, createContext, useContext, type ReactNode } from 'react';
import type { StreakPick } from '@/lib/api/streaks';
import { NBA_STREAKS_API } from '@/lib/api/streaks';
import { gamblyLegFromProp } from '@/lib/gambly';
import { fmtEtTip } from '@/lib/easternDate';
import { fmtKickoff, isNflStreakFinderUiEnabled, isStreakFinderUiEnabled, propLabel } from '@/lib/streakDisplay';

/** Everything that differs between the NBA and NFL Streak Finder. Components read fields off this; they never branch on `key`. */
export interface StreakLeague {
  key: 'NBA' | 'NFL';
  /** API prefix, e.g. '/api/v1/nfl/streaks'. */
  apiBase: string;
  /** `league` prop for TeamGlyph. */
  glyphLeague: string;
  /** 'nba-id': NBA CDN by numeric id. 'url': the pick's `headshot_url`. */
  headshot: 'nba-id' | 'url';
  /** Market key -> full name (market filter). */
  marketNames: Record<string, string>;
  /** Market key -> short label. */
  marketShort: Record<string, string>;
  /** "Pts Over 24.5" / "Pass Yds Over 245.5" / "Anytime TD". */
  propText: (pick: Pick<StreakPick, 'market' | 'market_label' | 'side' | 'line'>) => string;
  /** The Gambly leg text for a pick. */
  gamble: (pick: StreakPick) => string;
  /** 'day': a board per date. 'week': a board per (season, week). */
  slateUnit: 'day' | 'week';
  /** Which extra columns the card's game tables show. */
  logColumns: { minutes: boolean; snapPct: boolean };
  /** Game time text: NBA "7:30 PM ET", NFL "Sun 1:00 PM ET". */
  fmtTip: (iso: string | null | undefined) => string;
  /** Near-miss text spells out a below-minimum sample ("below the 4-game minimum"). */
  explainLowSample: boolean;
  /** Whether a link to the page is on (env flag). */
  uiFlag: () => boolean;
  copy: {
    paywallTitle: string;
    paywallBody: string;
    /** Page subtitle. */
    subtitle: string;
    /** "today" | "this week": empty-state wording. */
    slateWord: string;
    /** Same, for a finished slate: "that day" | "that week". */
    pastSlateWord: string;
    /** Legend / readout label for a game the filters do not count. */
    excludedLabel: string;
    /** Lower-case form for the chart summary line ("2 under 10 min"). */
    excludedSummary: string;
    /** Header of the second filter chip. */
    positionHeader: string;
    /** Card section title for the head-to-head table. */
    matchupTitle: string;
    /** "tip" | "kickoff": the start-of-game word in warnings. */
    startWord: string;
    /** Ladder tag on the current rung: "Today" | "This week". */
    ladderNow: string;
  };
  /** Season-log x-axis: skip this many labels between ticks (recharts `interval`); null keeps the chart default. */
  logTickEvery: number | null;
}

export const NBA_STREAK_LEAGUE: StreakLeague = {
  key: 'NBA',
  apiBase: NBA_STREAKS_API,
  glyphLeague: 'NBA',
  headshot: 'nba-id',
  marketNames: {
    points: 'Points', rebounds: 'Rebounds', assists: 'Assists', three_pt_made: '3-pointers', pra: 'PRA', steals: 'Steals', blocks: 'Blocks',
  },
  marketShort: {
    points: 'PTS', rebounds: 'REB', assists: 'AST', three_pt_made: '3PM', pra: 'PRA', steals: 'STL', blocks: 'BLK',
  },
  propText: propLabel,
  gamble: (p) => gamblyLegFromProp({ player: p.player_name, side: p.side, line: p.line, market: p.market, price: p.price, book: p.book }),
  slateUnit: 'day',
  logColumns: { minutes: true, snapPct: false },
  fmtTip: fmtEtTip,
  explainLowSample: false,
  uiFlag: () => isStreakFinderUiEnabled(),
  copy: {
    paywallTitle: 'Streak Finder is a PRO feature',
    paywallBody: "Rules-based NBA props that clear 90% on five filters, with the sample behind every number. Upgrade to see today's board.",
    subtitle: "A rules-based filter: five hit-rate checks against today's line. It surfaces props with a long record, not a guaranteed edge.",
    slateWord: 'today',
    pastSlateWord: 'that day',
    excludedLabel: 'Under 10 min (not counted)',
    excludedSummary: 'under 10 min',
    positionHeader: 'Pos',
    matchupTitle: 'Matchup games',
    startWord: 'tip',
    ladderNow: 'Today',
  },
  logTickEvery: null,
};

const NFL_MARKET_SHORT: Record<string, string> = { passing_yards: 'Pass Yds', receiving_yards: 'Rec Yds', anytime_td: 'Anytime TD' };

export const NFL_STREAK_LEAGUE: StreakLeague = {
  key: 'NFL',
  apiBase: '/api/v1/nfl/streaks',
  glyphLeague: 'NFL',
  headshot: 'url',
  marketNames: { passing_yards: 'Passing yards', receiving_yards: 'Receiving yards', anytime_td: 'Anytime TD' },
  marketShort: NFL_MARKET_SHORT,
  propText: (p) => {
    const short = NFL_MARKET_SHORT[p.market] ?? (p.market_label || p.market);
    return p.market === 'anytime_td' ? short : `${short} ${p.side === 'under' ? 'Under' : 'Over'} ${p.line}`;
  },
  gamble: NBA_STREAK_LEAGUE.gamble,
  slateUnit: 'week',
  logColumns: { minutes: false, snapPct: true },
  fmtTip: fmtKickoff,
  explainLowSample: true,
  uiFlag: () => isNflStreakFinderUiEnabled(),
  copy: {
    paywallTitle: 'Streak Finder is a PRO feature',
    paywallBody: "Rules-based NFL props that clear 90% on five filters, with the sample behind every number. Upgrade to see this week's board.",
    subtitle: "A rules-based filter: five hit-rate checks against the posted line. NFL samples are small, so every sample size is shown.",
    slateWord: 'this week',
    pastSlateWord: 'that week',
    excludedLabel: 'Under 25% snaps (not counted)',
    excludedSummary: 'under 25% snaps',
    positionHeader: 'Def',
    matchupTitle: 'Games vs opponent',
    startWord: 'kickoff',
    ladderNow: 'This week',
  },
  logTickEvery: 1,
};

const StreakLeagueContext = createContext<StreakLeague>(NBA_STREAK_LEAGUE);

/** Defaults to NBA, so the NBA route needs no provider. */
export function StreakLeagueProvider({ league, children }: { league: StreakLeague; children: ReactNode }) {
  return createElement(StreakLeagueContext.Provider, { value: league }, children);
}

export const useStreakLeague = (): StreakLeague => useContext(StreakLeagueContext);
