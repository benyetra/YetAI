'use client';

import { ChevronLeft, ChevronRight } from 'lucide-react';
import type { StreakBoard } from '@/lib/api/streaks';
import { sameWeek, weekIsPast, weekNav, type BoardState, type WeekKey } from '@/lib/streakBoardState';

/** NFL slate selector: previous / next week around the selected one, current week marked. */
export default function StreakWeekPicker({
  state,
  board,
  defaultWeek,
  onChange,
}: {
  state: BoardState;
  board: StreakBoard | null;
  defaultWeek: WeekKey | null;
  onChange: (patch: Partial<BoardState>) => void;
}) {
  const boardWeek = board?.season != null && board.week != null ? { season: board.season, week: board.week } : null;
  const cur = state.season != null && state.week != null ? { season: state.season, week: state.week } : defaultWeek ?? boardWeek;
  const isCurrent = state.week == null || sameWeek(cur, defaultWeek);
  // Reserve the sub-line under the label for every week so the label never jumps.
  // A direct link to an old week never learns the default week, so a fully kicked-off board counts as final too.
  const earlier = (!!board && weekIsPast(board.games)) || !!cur && !!defaultWeek && (cur.season < defaultWeek.season || (cur.season === defaultWeek.season && cur.week < defaultWeek.week));
  const { prev, next } = weekNav(board?.weeks ?? [], cur, defaultWeek);
  const label = !cur ? '' : board?.weeks?.find((w) => sameWeek(w, cur))?.label ?? (sameWeek(cur, boardWeek) ? board?.week_label : undefined) ?? `Week ${cur.week}`;
  // The default week is written as no params at all, so the plain URL stays the current week.
  const go = (w: WeekKey) => onChange(sameWeek(w, defaultWeek) ? { season: null, week: null, game: '', pick: null } : { ...w, game: '', pick: null });
  return (
    <div className="sb-week" role="group" aria-label="Week">
      <button type="button" className="btn btn-sm sb-week-btn" aria-label="Previous week" disabled={!prev} onClick={() => prev && go(prev)}>
        <ChevronLeft size={16} aria-hidden />
      </button>
      <span className="sb-week-label" aria-live="polite">
        <span className="sb-week-name">{label || ' '}</span>
        {isCurrent && cur ? <span className="sb-week-now"><span aria-hidden className="sb-week-dot" />This week<span className="sr-only"> (current week)</span></span> : cur ? <span className="sb-week-now is-sub">{earlier ? 'Final' : 'Upcoming'}</span> : null}
      </span>
      <button type="button" className="btn btn-sm sb-week-btn" aria-label="Next week" disabled={!next} onClick={() => next && go(next)}>
        <ChevronRight size={16} aria-hidden />
      </button>
    </div>
  );
}
