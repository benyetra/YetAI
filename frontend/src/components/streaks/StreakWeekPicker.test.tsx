import { render, screen } from '@testing-library/react';
import type { StreakBoard } from '@/lib/api/streaks';
import type { BoardState } from '@/lib/streakBoardState';
import StreakWeekPicker from './StreakWeekPicker';

const wk = (week: number) => ({ season: 2026, week, label: `Week ${week}` });
const board = (week: number, tip: string) => ({ season: 2026, week, week_label: `Week ${week}`, weeks: [wk(13), wk(12)], games: [{ tip_time: tip }] }) as unknown as StreakBoard;
const state = (week: number) => ({ season: 2026, week }) as unknown as BoardState;
const sub = (b: StreakBoard, s: BoardState, def: { season: number; week: number } | null) => {
  render(<StreakWeekPicker state={s} board={b} defaultWeek={def} onChange={() => {}} />);
  return screen.getByText(/^(Final|Upcoming)$/i).textContent;
};

describe('week selector sub-label', () => {
  it('a direct link to a graded week reads Final even before the default week is known', () => {
    expect(sub(board(12, '2020-01-01T18:00:00Z'), state(12), null)).toBe('Final');
  });
  it('older than the default week reads Final', () => {
    expect(sub(board(12, '2999-01-01T18:00:00Z'), state(12), { season: 2026, week: 13 })).toBe('Final');
  });
  it('a newer week reads Upcoming', () => {
    expect(sub(board(14, '2999-01-01T18:00:00Z'), state(14), { season: 2026, week: 13 })).toBe('Upcoming');
  });
});
