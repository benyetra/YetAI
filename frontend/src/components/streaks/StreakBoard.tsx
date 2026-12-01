'use client';

import { useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react';
import { CalendarClock, PowerOff } from 'lucide-react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { PredictionsError, PredictionsPaywall } from '@/components/PredictionsTable';
import { EmptyState } from '@/components/yetai/primitives';
import StreakFilters from './StreakFilters';
import StreakPlayerCard from './StreakPlayerCard';
import StreakRecordLine from './StreakRecordLine';
import StreakRow from './StreakRow';
import { StreakApiError, fetchStreakBoard, fetchStreakRecord, type StreakBoard as Board, type StreakBoardRecord, type StreakPick } from '@/lib/api/streaks';
import { EDGE_TITLE } from '@/lib/streakDisplay';
import { NBA_STREAK_LEAGUE, StreakLeagueProvider, useStreakLeague, type StreakLeague } from '@/lib/streakLeague';
import { easternIso } from '@/lib/easternDate';
import {
  boardApiParams, buildBoardQuery, emptyKind, filterByGame, filterByPlayer, hasActiveFilters, orderPicks, parseBoardState, sameWeek, weekIsPast, type BoardState, type WeekKey,
} from '@/lib/streakBoardState';

export default function StreakBoard({ league = NBA_STREAK_LEAGUE, ...props }: { onUpgrade: () => void; showGamble?: boolean; league?: StreakLeague }) {
  return <StreakLeagueProvider league={league}><StreakBoardInner {...props} /></StreakLeagueProvider>;
}

function StreakBoardInner({ onUpgrade, showGamble = true }: { onUpgrade: () => void; showGamble?: boolean }) {
  const league = useStreakLeague();
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const today = easternIso();
  const state = useMemo(() => parseBoardState(sp, today, league.slateUnit), [sp, today, league.slateUnit]);
  const [board, setBoard] = useState<Board | null>(null);
  const [fallbackRecord, setFallbackRecord] = useState<StreakBoardRecord | null>(null);
  const [error, setError] = useState<StreakApiError | Error | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [openedPick, setOpenedPick] = useState<StreakPick | null>(null);
  // Week leagues: the API's current week, learnt from a request that named no week.
  const [defaultWeek, setDefaultWeek] = useState<WeekKey | null>(null);

  // Filters replace the URL; opening a card pushes one entry so Back closes it.
  const update = useCallback(
    (patch: Partial<BoardState>, push = false) => {
      const url = `${pathname}${buildBoardQuery({ ...state, ...patch }, today)}`;
      if (push) router.push(url, { scroll: false });
      else router.replace(url, { scroll: false });
    },
    [router, pathname, state, today],
  );

  // Return focus to the row button that opened the card, however it closed (Escape, X, Back).
  const lastOpened = useRef<number | null>(null);
  useEffect(() => {
    if (state.pick != null) { lastOpened.current = state.pick; return; }
    const id = lastOpened.current;
    lastOpened.current = null;
    if (id != null) window.setTimeout(() => document.querySelector<HTMLElement>(`[data-pick-open="${id}"]`)?.focus(), 0);
  }, [state.pick]);

  const apiKey = JSON.stringify(boardApiParams(state));
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchStreakBoard(JSON.parse(apiKey), league.apiBase)
      .then((b) => !cancelled && setBoard(b))
      .catch((e) => !cancelled && setError(e instanceof Error ? e : new Error(String(e))))
      .finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [apiKey, attempt, league.apiBase]);

  const record = board?.record ?? fallbackRecord;
  useEffect(() => {
    if (!board || board.record) return;
    fetchStreakRecord(30, league.apiBase).then((r) => setFallbackRecord({ days: r.days, qualified: r.tiers.qualified, near_miss: r.tiers.near_miss })).catch(() => {});
  }, [board, league.apiBase]);

  useEffect(() => {
    if (league.slateUnit === 'week' && state.week == null && board && !loading && board.season != null && board.week != null) setDefaultWeek({ season: board.season, week: board.week });
  }, [league.slateUnit, state.week, board, loading]);

  // Day leagues: a board dated before today. Week leagues: every game of the week has kicked off (see weekIsPast).
  // Computed once per render of a fetched board: a page left open past the last kickoff keeps "Gamble It" until reload (accepted).
  const isPast = league.slateUnit === 'week' ? !!board && weekIsPast(board.games) : state.date < today;
  // Typing stays responsive on long boards: the input updates now, the row filter catches up.
  const deferredQ = useDeferredValue(state.q);
  const picks = useMemo(() => orderPicks(filterByPlayer(filterByGame(board?.picks ?? [], state.game), deferredQ)), [board, state.game, deferredQ]);

  if (error instanceof StreakApiError && error.status === 403) {
    return (
      <PredictionsPaywall
        onUpgrade={onUpgrade}
        title={league.copy.paywallTitle}
        body={league.copy.paywallBody}
      />
    );
  }
  if (error instanceof StreakApiError && error.status === 404 && error.detail === 'streak_finder_disabled') {
    return (
      <section className="card" style={{ padding: 40, textAlign: 'center' }}>
        <PowerOff size={40} aria-hidden style={{ margin: '0 auto 12px', color: 'var(--text-3)' }} />
        <h3 className="type-section-title" style={{ marginBottom: 8 }}>Streak Finder isn&apos;t switched on yet</h3>
        <p className="dim" style={{ maxWidth: 400, margin: '0 auto', fontSize: 13 }}>Check back soon.</p>
      </section>
    );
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
    ['all', 'All props', undefined],
  ];
  const empty = emptyKind(picks.length, state);
  const nothingAtAll = !!counts && counts.qualified === 0 && counts.near_miss === 0;

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      <StreakRecordLine record={record} linesAsOf={league.slateUnit === 'week' && counts && counts.qualified === 0 && counts.near_miss === 0 && !board?.picks.length ? null : board?.lines_as_of ?? null} starters={board?.starters ?? ''} pastDate={isPast ? (league.slateUnit === 'week' ? board?.date ?? state.date : state.date) : null} pastLabel={isPast && league.slateUnit === 'week' ? board?.week_label ?? null : null} tier={state.tab === 'all' ? 'qualified' : state.tab} anyPrice={(board?.picks ?? []).some((p) => p.price != null)} />
      {board?.availability === 'report_pending' && !isPast ? (
        <p className="dim" data-testid="streak-availability" style={{ margin: '-4px 0 0', fontSize: 12.5 }}>Injury report for this week isn&apos;t out yet</p>
      ) : null}
      <StreakFilters state={state} board={board} onChange={update} defaultWeek={defaultWeek} />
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
          <div className={league.slateUnit === 'week' ? 'sb-wk-empty' : undefined} style={{ padding: league.slateUnit === 'week' ? 8 : 24 }}>
            {empty === 'board' && league.slateUnit === 'week' && !isPast && counts?.qualified === 0 && counts.near_miss === 0 && !board?.picks.length && board?.previous_week && (state.week == null || sameWeek(defaultWeek, { season: state.season ?? 0, week: state.week })) ? (
              <EmptyState
                icon={<CalendarClock size={20} aria-hidden />}
                title={`Lines for ${board.week_label ?? `Week ${board.week}`} aren't posted yet`}
                body="Props appear here once sportsbooks post lines."
                action={<button type="button" className="btn btn-sm" onClick={() => { const w = board.previous_week as WeekKey; update({ season: w.season, week: w.week, game: '', pick: null }); }}>See Week {board.previous_week.week}</button>}
              />
            ) : empty === 'board' ? (
              <EmptyState
                title={state.tab === 'all' ? 'No props with a posted line yet' : state.tab === 'near_miss' ? `No near misses ${league.copy.slateWord}` : nothingAtAll ? `No props qualified or came close ${league.copy.slateWord}` : `No props cleared the bar ${league.copy.slateWord}`}
                body={state.tab === 'qualified' && !nothingAtAll ? 'Check the Near Miss tab for props that fell just short.' : undefined}
              />
            ) : (
              <EmptyState
                title="No props match these filters"
                action={hasActiveFilters(state) ? (
                  <button type="button" className="btn btn-sm" onClick={() => update({ q: '', market: '', game: '', side: '', minPrice: null })}>Clear filters</button>
                ) : undefined}
              />
            )}
          </div>
        ) : (
          <>
          <div className={`sb-head${league.slateUnit === 'week' ? ' sb-head-wk' : ''}`} aria-hidden="true">
            <span>Player</span><span>Prop</span><span>Price</span>
            <span className="sb-head-chips"><span>L10</span><span>{league.copy.positionHeader}</span><span>Szn</span><span>Venue</span><span>Rest</span></span>
            <span className="r" title={EDGE_TITLE}>Edge</span><span />
          </div>
          <ul className="sb-list">
            {picks.map((p) => (
              <StreakRow key={p.id} pick={p} isPast={isPast} onOpen={(pk) => { setOpenedPick(pk); update({ pick: pk.id }, true); }} />
            ))}
          </ul>
          </>
        )}
      </section>
      {state.pick != null ? (
        <StreakPlayerCard
          pickId={state.pick}
          initialPick={openedPick?.id === state.pick ? openedPick : board?.picks.find((p) => p.id === state.pick) ?? null}
          onClose={() => update({ pick: null })}
          showGamble={showGamble && !isPast}
          isPast={isPast}
        />
      ) : null}
    </div>
  );
}
