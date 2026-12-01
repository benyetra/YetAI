import type { StreakBoardRecord } from '@/lib/api/streaks';
import { fmtRate, fmtSigned, fmtWeekdayDate } from '@/lib/streakDisplay';
import { fmtEtClock } from '@/lib/easternDate';

export default function StreakRecordLine({
  record,
  linesAsOf,
  starters,
  pastDate,
  pastLabel,
  tier = 'qualified',
  hasGames = true,
}: {
  record: StreakBoardRecord | null;
  linesAsOf: string | null;
  starters: string;
  /** ISO date when viewing a past board: freshness then reads "Graded results", not "Lines as of". */
  pastDate?: string | null;
  /** Overrides the date in the past-board freshness text (NFL: "Week 12"). */
  pastLabel?: string | null;
  /** Which tier's record the strip shows (follows the selected tab). */
  tier?: 'qualified' | 'near_miss';
  /** False when the board lists no games (and has no `lines_as_of`): only then are lines "not yet posted". */
  hasGames?: boolean;
}) {
  const q = record?.[tier];
  const tone = (n: number | null | undefined) => (n == null || n === 0 ? '' : n > 0 ? ' up' : ' down');
  const fresh = pastDate
    ? `Graded results · ${pastLabel ?? fmtWeekdayDate(pastDate)}`
    : `${linesAsOf ? `Lines as of ${fmtEtClock(linesAsOf)}` : hasGames ? 'Line time unavailable' : 'Lines not yet posted'}${starters ? ` · starters ${starters}` : ''}`;
  return (
    <div className="sb-record" data-testid="streak-record">
      <span className="sb-record-group">
        <span className="sb-record-label">{tier === 'near_miss' ? 'Near Miss' : 'Qualified'} record · last {record?.days ?? 30} days</span>
        {q && q.picks > 0 ? (
          <>
            <span className="mono" title="Hits–misses–pushes">{q.hits}–{q.misses}–{q.pushes}</span> ·{' '}
            <span className="mono">{fmtRate(q.hit_rate)}</span> hit rate ·{' '}
            <span className={`mono${tone(q.units)}`}>{fmtSigned(q.units, 'u')}</span> · ROI{' '}
            <span className={`mono${tone(q.roi)}`}>{q.roi != null ? fmtSigned(q.roi * 100, '%') : '—'}</span> at posted price
            {q.avg_line_clv != null ? <> · avg CLV <span className={`mono${tone(q.avg_line_clv)}`} data-testid="streak-record-clv">{fmtSigned(q.avg_line_clv, '')}</span></> : null}
          </>
        ) : (
          <span>No graded picks yet</span>
        )}
      </span>
      <span className="sb-record-group sb-record-fresh" data-testid="streak-freshness">{fresh}</span>
    </div>
  );
}
