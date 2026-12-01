'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { PredictionsError, PredictionsPaywall } from '@/components/PredictionsTable';
import { EmptyState } from '@/components/yetai/primitives';
import StreakFilters from './StreakFilters';
import StreakPlayerCard from './StreakPlayerCard';
import StreakRecordLine from './StreakRecordLine';
import StreakRow from './StreakRow';
import { StreakApiError, fetchStreakBoard, fetchStreakRecord, type StreakBoard as Board, type StreakBoardRecord, type StreakPick } from '@/lib/api/streaks';
import { easternIso } from '@/lib/easternDate';
import {
  boardApiParams, buildBoardQuery, filterByGame, hasActiveFilters, orderPicks, parseBoardState, type BoardState,
} from '@/lib/streakBoardState';

export default function StreakBoard({ onUpgrade, showGamble = true }: { onUpgrade: () => void; showGamble?: boolean }) {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const today = easternIso();
  const state = useMemo(() => parseBoardState(sp, today), [sp, today]);
  const [board, setBoard] = useState<Board | null>(null);
  const [fallbackRecord, setFallbackRecord] = useState<StreakBoardRecord | null>(null);
  const [error, setError] = useState<StreakApiError | Error | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [openedPick, setOpenedPick] = useState<StreakPick | null>(null);

  const update = useCallback(
    (patch: Partial<BoardState>) => router.replace(`${pathname}${buildBoardQuery({ ...state, ...patch }, today)}`, { scroll: false }),
    [router, pathname, state, today],
  );

  const apiKey = JSON.stringify(boardApiParams(state));
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchStreakBoard(JSON.parse(apiKey))
      .then((b) => !cancelled && setBoard(b))
      .catch((e) => !cancelled && setError(e instanceof Error ? e : new Error(String(e))))
      .finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [apiKey, attempt]);

  const record = board?.record ?? fallbackRecord;
  useEffect(() => {
    if (!board || board.record) return;
    fetchStreakRecord(30).then((r) => setFallbackRecord({ days: r.days, qualified: r.tiers.qualified, near_miss: r.tiers.near_miss })).catch(() => {});
  }, [board]);

  const isPast = state.date < today;
  const picks = useMemo(() => orderPicks(filterByGame(board?.picks ?? [], state.game)), [board, state.game]);

  if (error instanceof StreakApiError && error.status === 403) return <PredictionsPaywall onUpgrade={onUpgrade} />;
  if (error instanceof StreakApiError && error.status === 404 && error.detail === 'streak_finder_disabled') {
    return <EmptyState title="Streak Finder isn't switched on yet" body="Check back soon." />;
  }
  if (error) {
    return (
      <div style={{ display: 'grid', gap: 12 }}>
        <PredictionsError message={error.message} />
        <div><button type="button" className="btn btn-sm" onClick={() => setAttempt((n) => n + 1)}>Retry</button></div>
      </div>
    );
  }

  const counts = board?.counts;
  const tabs: Array<[BoardState['tab'], string, number | undefined]> = [
    ['qualified', 'Qualified', counts?.qualified],
    ['near_miss', 'Near Miss', counts?.near_miss],
  ];
  const boardEmpty = !loading && (board?.picks.length ?? 0) === 0;

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      <StreakRecordLine record={record} linesAsOf={board?.lines_as_of ?? null} starters={board?.starters ?? ''} />
      <StreakFilters state={state} board={board} onChange={update} />
      <div className="tabs sb-tabs" role="tablist" aria-label="Tier" style={{ justifySelf: 'start' }}>
        {tabs.map(([key, label, n]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={state.tab === key}
            className={state.tab === key ? 'active' : ''}
            onClick={() => update({ tab: key, pick: null })}
          >
            {label}
            {n != null ? <span className="sb-count">{n}</span> : null}
          </button>
        ))}
      </div>
      <section className="card" style={{ padding: 0, overflow: 'hidden' }} aria-busy={loading}>
        {loading ? (
          <ul className="sb-list" aria-label="Loading picks">
            {Array.from({ length: 6 }, (_, i) => <li key={i} className="sb-skel" />)}
          </ul>
        ) : picks.length === 0 ? (
          <div style={{ padding: 24 }}>
            {boardEmpty ? (
              <EmptyState
                title={state.tab === 'qualified' ? 'No props cleared the bar today' : 'No near misses today'}
                body={state.tab === 'qualified' ? 'Check the Near Miss tab for props that fell just short.' : undefined}
              />
            ) : (
              <EmptyState
                title="No props match these filters"
                action={hasActiveFilters(state) ? (
                  <button type="button" className="btn btn-sm" onClick={() => update({ market: '', game: '', side: '', minPrice: null })}>Clear filters</button>
                ) : undefined}
              />
            )}
          </div>
        ) : (
          <ul className="sb-list">
            {picks.map((p) => (
              <StreakRow key={p.id} pick={p} isPast={isPast} onOpen={(pk) => { setOpenedPick(pk); update({ pick: pk.id }); }} />
            ))}
          </ul>
        )}
      </section>
      {state.pick != null ? (
        <StreakPlayerCard
          pickId={state.pick}
          initialPick={openedPick?.id === state.pick ? openedPick : board?.picks.find((p) => p.id === state.pick) ?? null}
          onClose={() => update({ pick: null })}
          showGamble={showGamble && !isPast}
        />
      ) : null}
    </div>
  );
}
