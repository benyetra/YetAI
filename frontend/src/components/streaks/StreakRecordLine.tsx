import type { StreakBoardRecord } from '@/lib/api/streaks';
import { fmtRate } from '@/lib/streakDisplay';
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
  const units = q ? `${q.units >= 0 ? '+' : ''}${q.units.toFixed(1)}u` : '';
  return (
    <div className="sb-record" data-testid="streak-record">
      <span>
        {linesAsOf ? `Lines as of ${fmtEtClock(linesAsOf)}` : 'Lines not yet posted'}
        {starters ? ` · starters ${starters}` : ''}
      </span>
      {q && q.picks > 0 ? (
        <span>
          Last {record?.days ?? 30} days:{' '}
          <span className="mono">{fmtRate(q.hit_rate)}</span> hit rate ·{' '}
          <span className="mono">{units}</span> · ROI{' '}
          <span className="mono">{q.roi != null ? `${q.roi >= 0 ? '+' : ''}${(q.roi * 100).toFixed(1)}%` : '—'}</span> at posted price ·{' '}
          <span className="mono">{q.hits + q.misses + q.pushes} graded</span>
        </span>
      ) : (
        <span>Last {record?.days ?? 30} days: No graded picks yet</span>
      )}
    </div>
  );
}
