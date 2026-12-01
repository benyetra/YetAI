import type { StreakBoardRecord } from '@/lib/api/streaks';
import { fmtRate, fmtSigned } from '@/lib/streakDisplay';
import { fmtEtClock } from '@/lib/easternDate';

export default function StreakRecordLine({
  record,
  linesAsOf,
  starters,
}: {
  record: StreakBoardRecord | null;
  linesAsOf: string | null;
  starters: string;
}) {
  const q = record?.qualified;
  const units = q ? fmtSigned(q.units, 'u') : '';
  const tone = (n: number | null | undefined) => (n == null || n === 0 ? '' : n > 0 ? ' up' : ' down');
  return (
    <div className="sb-record" data-testid="streak-record">
      <span>
        {linesAsOf ? `Lines as of ${fmtEtClock(linesAsOf)}` : 'Lines not yet posted'}
        {starters ? ` · starters ${starters}` : ''}
      </span>
      {q && q.picks > 0 ? (
        <span>
          <span className="sb-record-label">Last {record?.days ?? 30} days</span>
          <span className="mono">{fmtRate(q.hit_rate)}</span> hit rate ·{' '}
          <span className={`mono${tone(q.units)}`}>{units}</span> · ROI{' '}
          <span className={`mono${tone(q.roi)}`}>{q.roi != null ? fmtSigned(q.roi * 100, '%') : '—'}</span> at posted price ·{' '}
          <span className="mono">{q.hits + q.misses + q.pushes} graded</span>
        </span>
      ) : (
        <span><span className="sb-record-label">Last {record?.days ?? 30} days</span>No graded picks yet</span>
      )}
    </div>
  );
}
