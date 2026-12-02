'use client';

import { useState } from 'react';
import { SlidersHorizontal } from 'lucide-react';
import type { StreakBoard, StreakSide } from '@/lib/api/streaks';
import type { BoardState } from '@/lib/streakBoardState';
import type { WeekKey } from '@/lib/streakBoardState';
import { CLEARED_FILTERS, MIN_EDGE_OPTIONS, STREAK_SORTS, hasActiveFilters, type StreakSort } from '@/lib/streakBoardState';
import { useStreakLeague } from '@/lib/streakLeague';
import StreakWeekPicker from './StreakWeekPicker';


export default function StreakFilters({
  state,
  board,
  onChange,
  defaultWeek = null,
}: {
  state: BoardState;
  board: StreakBoard | null;
  onChange: (patch: Partial<BoardState>) => void;
  /** Week leagues: the API's default (current) week once known. */
  defaultWeek?: WeekKey | null;
}) {
  const league = useStreakLeague();
  const [open, setOpen] = useState(false);
  const active = [state.market, state.game, state.side, state.minPrice != null, state.minEdge != null].filter(Boolean).length;
  return (
    <div className="card sb-toolbar" role="group" aria-label="Streak filters">
      {league.slateUnit === 'day' ? (
        <input
          type="date"
          className="input"
          aria-label="Date"
          value={state.date}
          onChange={(e) => e.target.value && onChange({ date: e.target.value, pick: null })}
          style={{ width: 'auto' }}
        />
      ) : (
        <StreakWeekPicker state={state} board={board} defaultWeek={defaultWeek} onChange={onChange} />
      )}
      <input
        type="search"
        className="input sb-search"
        aria-label="Search any player"
        placeholder="Search any player"
        title="Every prop with a posted line, including ones that don't meet the filters"
        value={state.q}
        // Searching looks across every scored prop, not just the ones that cleared the bar.
        onChange={(e) => onChange({ q: e.target.value, ...(e.target.value && state.tab !== 'all' ? { tab: 'all' as const } : {}) })}
      />
      <button
        type="button"
        className="btn btn-sm sb-filters-btn"
        aria-expanded={open}
        aria-controls="sb-filter-controls"
        onClick={() => setOpen((o) => !o)}
      >
        <SlidersHorizontal size={14} aria-hidden /> Filters
        {active > 0 ? <span className="sb-count" aria-label={`${active} active`}>{active}</span> : null}
      </button>
      <div id="sb-filter-controls" className={`sb-filter-controls${open ? ' is-open' : ''}`}>
      <select className="select" aria-label="Market" value={state.market} onChange={(e) => onChange({ market: e.target.value })}>
        <option value="">All markets</option>
        {(board?.markets ?? []).map((m) => (
          <option key={m} value={m}>{league.marketNames[m] ?? m}</option>
        ))}
      </select>
      <select className="select" aria-label="Game" value={state.game} onChange={(e) => onChange({ game: e.target.value })}>
        <option value="">All games</option>
        {(board?.games ?? []).map((g) => (
          <option key={g.event_id} value={g.event_id}>{league.slateUnit === 'week' && g.tip_time ? `${g.matchup} · ${league.fmtTip(g.tip_time)}` : g.matchup}</option>
        ))}
      </select>
      <select
        className="select"
        aria-label="Over or under"
        value={state.side}
        onChange={(e) => onChange({ side: e.target.value as StreakSide | '' })}
      >
        <option value="">Over &amp; Under</option>
        <option value="over">Over</option>
        <option value="under">Under</option>
      </select>
      <select
        className="select"
        aria-label="Minimum price"
        title="Hide anything priced worse than this"
        value={state.minPrice == null ? '' : String(state.minPrice)}
        onChange={(e) => onChange({ minPrice: e.target.value === '' ? null : Number(e.target.value) })}
      >
        <option value="">Min price: Any</option>
        {[-250, -200, -150, 100].map((p) => (
          <option key={p} value={p}>{`Min price: ${p > 0 ? `+${p}` : p}`}</option>
        ))}
      </select>
      <select
        className="select"
        aria-label="Minimum edge"
        title="Hide anything whose edge (hit rate minus implied probability) is below this"
        value={state.minEdge == null ? '' : String(Math.round(state.minEdge * 100))}
        onChange={(e) => onChange({ minEdge: e.target.value === '' ? null : Number(e.target.value) / 100 })}
      >
        <option value="">Min edge: Any</option>
        {MIN_EDGE_OPTIONS.map((pts) => (
          <option key={pts} value={pts}>{`Min edge: ${pts === 0 ? 'Positive' : `+${pts}%`}`}</option>
        ))}
      </select>
      <select
        className="select"
        aria-label="Sort by"
        title="Withdrawn picks always sit at the bottom"
        value={state.sort}
        onChange={(e) => onChange({ sort: e.target.value as StreakSort })}
      >
        {STREAK_SORTS.map(([key, label]) => (
          <option key={key} value={key}>{label}</option>
        ))}
      </select>
      {hasActiveFilters(state) ? (
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange(CLEARED_FILTERS)}>
          Clear filters
        </button>
      ) : null}
      </div>
    </div>
  );
}
