'use client';

import type { StreakBoard, StreakSide } from '@/lib/api/streaks';
import type { BoardState } from '@/lib/streakBoardState';
import { hasActiveFilters } from '@/lib/streakBoardState';

const MARKET_NAMES: Record<string, string> = {
  points: 'Points', rebounds: 'Rebounds', assists: 'Assists', three_pt_made: '3-pointers', pra: 'PRA', steals: 'Steals', blocks: 'Blocks',
};

export default function StreakFilters({
  state,
  board,
  onChange,
}: {
  state: BoardState;
  board: StreakBoard | null;
  onChange: (patch: Partial<BoardState>) => void;
}) {
  return (
    <div className="card sb-toolbar" role="group" aria-label="Streak filters">
      <input
        type="date"
        className="input"
        aria-label="Date"
        value={state.date}
        onChange={(e) => e.target.value && onChange({ date: e.target.value, pick: null })}
        style={{ width: 'auto' }}
      />
      <select className="select" aria-label="Market" value={state.market} onChange={(e) => onChange({ market: e.target.value })}>
        <option value="">All markets</option>
        {(board?.markets ?? []).map((m) => (
          <option key={m} value={m}>{MARKET_NAMES[m] ?? m}</option>
        ))}
      </select>
      <select className="select" aria-label="Game" value={state.game} onChange={(e) => onChange({ game: e.target.value })}>
        <option value="">All games</option>
        {(board?.games ?? []).map((g) => (
          <option key={g.event_id} value={g.event_id}>{g.matchup}</option>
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
        value={state.minPrice == null ? '' : String(state.minPrice)}
        onChange={(e) => onChange({ minPrice: e.target.value === '' ? null : Number(e.target.value) })}
      >
        <option value="">Any price</option>
        {[-200, -175, -150, -125, -110].map((p) => (
          <option key={p} value={p}>{`${p} or better`}</option>
        ))}
      </select>
      {hasActiveFilters(state) ? (
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange({ market: '', game: '', side: '', minPrice: null })}>
          Clear filters
        </button>
      ) : null}
    </div>
  );
}
