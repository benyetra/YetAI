'use client';

import { useEffect, useState } from 'react';
import { Dialog, DialogBackdrop, DialogPanel, DialogTitle } from '@headlessui/react';
import { AlertTriangle, X } from 'lucide-react';
import { fetchStreakPick, StreakApiError, type StreakPick, type StreakPickDetail } from '@/lib/api/streaks';
import { fmtEtTip } from '@/lib/easternDate';
import { fmtOdds } from '@/lib/yetai-format';
import { gamblyLegFromProp } from '@/lib/gambly';
import { EDGE_TITLE, PASS_RATE, RESULT_TEXT, bookLabel, fmtEdge, fmtShortDate, filterChip, nearMissText, propLabel, warningText, withdrawnText } from '@/lib/streakDisplay';
import BreakdownBars, { type BreakdownItem } from '@/components/yetai/BreakdownBars';
import GambleItButton from '@/components/yetai/GambleItButton';
import PlayerHeadshot from '@/components/yetai/PlayerHeadshot';
import { TeamGlyph } from '@/components/yetai/primitives';
import { LadderChart, Last10Chart, SeasonLogChart } from './card/Charts';

export interface StreakPlayerCardProps {
  pickId: number | null;
  initialPick?: StreakPick | null;
  onClose: () => void;
  showGamble?: boolean;
}

const label = { fontSize: 11, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-3)' } as const;

function Skeleton({ h }: { h: number }) {
  return <div aria-hidden style={{ height: h, borderRadius: 8, background: 'var(--surface-2)' }} />;
}

export function scorecardItems(pick: StreakPick): BreakdownItem[] {
  const toItem = (f: StreakPick['filters'][number], separated = false): BreakdownItem => {
    const c = filterChip(f);
    const off = c.tone === 'off' || f.rate == null;
    const tone = c.tone === 'pass' ? 'pass' : c.tone === 'near' ? 'near' : 'neutral';
    let rightText = `${c.sample} · ${c.rateText}`;
    let barStyle: BreakdownItem['barStyle'];
    if (off) { rightText = 'off'; barStyle = 'none'; }
    else if (c.tone === 'low') { rightText = `low sample (${f.games} of ${f.min_games} needed)`; barStyle = 'hatch'; }
    else if (c.tone === 'fallback') { rightText = "vs team · can't qualify"; barStyle = 'dim'; }
    return {
      key: f.key,
      label: f.label,
      sublabel: f.note ?? undefined,
      profit: 0,
      value: off ? 0 : (f.rate ?? 0),
      tone,
      separated,
      barStyle,
      sectionLabel: separated ? 'Context · not one of the five filters' : undefined,
      ariaLabel: c.ariaLabel,
      rightText,
    };
  };
  return [...pick.filters.map((f) => toItem(f)), ...pick.info_filters.map((f) => toItem(f, true))];
}

function Header({ pick, showGamble }: { pick: StreakPick; showGamble?: boolean }) {
  const better = pick.best_price != null && pick.price != null && pick.best_price > pick.price;
  const tip = pick.tip_time ? fmtEtTip(pick.tip_time) : '';
  const miss = pick.tier === 'near_miss' ? nearMissText(pick) : '';
  const canGamble = !!showGamble && !pick.withdrawn_reason && !pick.result && pick.price != null;
  const warn = { display: 'inline-flex', gap: 5, alignItems: 'center', color: 'var(--warn)' } as const;
  return (
    <div style={{ display: 'grid', gap: 6 }}>
      <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
        <PlayerHeadshot playerId={pick.player_id} name={pick.player_name} size={40} />
        <DialogTitle as="h2" style={{ margin: 0, fontSize: 19, fontWeight: 600, color: 'var(--text)', display: 'flex', gap: 8, alignItems: 'center', minWidth: 0 }}>
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{pick.player_name}</span>
          <TeamGlyph abbr={pick.team_abbr} league="NBA" size={18} />
        </DialogTitle>
        {canGamble ? (
          <div style={{ marginLeft: 'auto', flexShrink: 0 }}>
            <GambleItButton legs={[gamblyLegFromProp({ player: pick.player_name, side: pick.side, line: pick.line, market: pick.market, price: pick.price, book: pick.book })]} />
          </div>
        ) : null}
      </div>
      <div className="mono" style={{ fontSize: 14, color: 'var(--text-2)' }}>
        <span data-testid="streak-card-prop" style={{ fontSize: 18, fontWeight: 600, color: 'var(--text)' }}>{propLabel(pick)}</span>
        {' · '}
        {pick.price != null ? `${fmtOdds(pick.price)}${pick.book ? ` ${bookLabel(pick.book)}` : ''}` : 'No price'}
        {better ? <span style={{ color: 'var(--text-3)', whiteSpace: 'nowrap' }}> · best {fmtOdds(pick.best_price as number)} {bookLabel(pick.best_book)}</span> : null}
      </div>
      <div style={{ display: 'flex', gap: '4px 10px', flexWrap: 'wrap', alignItems: 'center', fontSize: 12.5, color: 'var(--text-2)' }}>
        <span className={`badge ${pick.tier === 'qualified' ? 'badge-ai' : 'badge-pending'}`} data-testid="streak-card-tier">
          {pick.tier === 'qualified' ? 'Qualified' : 'Near miss'}
        </span>
        {miss ? <span style={warn}><AlertTriangle size={13} aria-hidden />{miss}</span> : null}
        {pick.edge != null ? <span className="mono" title={EDGE_TITLE}>Edge {fmtEdge(pick.edge)}<span className="sr-only"> ({EDGE_TITLE.replace('Edge: ', '')})</span></span> : null}
        {pick.warnings.map((w) => <span key={w} style={warn}><AlertTriangle size={13} aria-hidden />{warningText(w)}</span>)}
        {pick.withdrawn_reason ? <span className="badge badge-loss">Withdrawn: {withdrawnText(pick.withdrawn_reason)}</span> : null}
        {pick.result ? <span className={`badge ${pick.result === 'hit' ? 'badge-win' : pick.result === 'miss' ? 'badge-loss' : 'badge-pending'}`}>{RESULT_TEXT[pick.result]}{pick.actual_value != null ? ` · ${pick.actual_value}` : ''}</span> : null}
        {pick.matchup_player ? (
          <span>vs {pick.matchup_player.name}{pick.matchup_player.source === 'projected' ? <span style={{ color: 'var(--text-3)' }}> · projected</span> : null}</span>
        ) : null}
        <span className="mono" style={{ color: 'var(--text-3)' }}>{pick.matchup}{tip ? ` · ${tip}` : ''}</span>
      </div>
    </div>
  );
}

function MatchupTable({ detail }: { detail: StreakPickDetail }) {
  const rows = detail.matchup_games;
  return (
    <section data-testid="streak-matchup" aria-label="Matchup games">
      <h3 style={{ ...label, margin: '0 0 8px' }}>Matchup games</h3>
      {rows.length ? (
        <div className="data-table-wrap">
          <table className="data-table sb-matchup">
            <thead>
              <tr><th>Date</th><th>Opp</th><th className="text-right">{detail.pick.market_label}</th><th className="text-right">Min</th><th className="text-right">Opp min</th><th>Result</th></tr>
            </thead>
            <tbody>
              {rows.map((g) => (
                <tr key={`${g.date}-${g.opponent_abbr}`}>
                  <td className="mono">{fmtShortDate(g.date)}</td>
                  <td>{g.opponent_abbr}</td>
                  <td className="mono text-right">{g.value}</td>
                  <td className="mono text-right">{g.minutes != null ? Math.round(g.minutes) : '—'}</td>
                  <td className="mono text-right">{g.opponent_player_minutes != null ? Math.round(g.opponent_player_minutes) : '—'}</td>
                  <td>{g.result ? <span className={`badge ${g.result === 'hit' ? 'badge-ai' : 'badge-pending'}`}>{RESULT_TEXT[g.result]}</span> : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="dim" style={{ fontSize: 13 }}>No games against this matchup starter yet.</p>
      )}
    </section>
  );
}

export default function StreakPlayerCard({ pickId, initialPick, onClose, showGamble }: StreakPlayerCardProps) {
  const [detail, setDetail] = useState<StreakPickDetail | null>(null);
  const [error, setError] = useState<StreakApiError | Error | null>(null);

  useEffect(() => {
    if (pickId == null) return;
    let cancelled = false;
    setDetail(null);
    setError(null);
    fetchStreakPick(pickId)
      .then((d) => { if (!cancelled) setDetail(d); })
      .catch((e: Error) => { if (!cancelled) setError(e); });
    return () => { cancelled = true; };
  }, [pickId]);

  if (pickId == null) return null;
  const pick = detail?.pick ?? initialPick ?? null;
  const status = error instanceof StreakApiError ? error.status : 0;
  const errText = status === 403 ? 'Streak Finder is part of the paid plan.' : status === 404 ? "This pick isn't available any more." : 'Could not load this pick. Try again.';

  return (
    <Dialog open onClose={onClose} className="relative z-50" data-testid="streak-card">
      <DialogBackdrop className="fixed inset-0 bg-black/70" />
      <div className="fixed inset-0 flex items-stretch sm:items-center justify-center sm:p-4">
        <DialogPanel
          data-testid="streak-card-panel"
          className="w-full sm:max-w-[880px] h-full sm:h-auto sm:max-h-[92vh] overflow-y-auto sm:rounded-xl border border-[var(--border-strong)] shadow-2xl"
          style={{ background: 'var(--surface)', padding: 16, position: 'relative' }}
        >
          <button type="button" onClick={onClose} aria-label="Close" data-testid="streak-card-close"
            className="p-2 rounded-lg hover:bg-[var(--surface-2)]" style={{ position: 'absolute', top: 10, right: 10 }}>
            <X className="w-5 h-5" style={{ color: 'var(--text-3)' }} />
          </button>
          {pick ? <div style={{ paddingRight: 36 }}><Header pick={pick} showGamble={showGamble} /></div> : (
            <>
              <DialogTitle className="sr-only">Pick details</DialogTitle>
              <Skeleton h={120} />
            </>
          )}
          {error ? (
            <p role="alert" data-testid="streak-card-error" style={{ marginTop: 16, fontSize: 13, color: 'var(--text-2)' }}>{errText}</p>
          ) : !detail ? (
            <div data-testid="streak-card-loading" style={{ display: 'grid', gap: 16, marginTop: 20 }}>
              <Skeleton h={250} /><Skeleton h={190} /><Skeleton h={290} />
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 22, marginTop: 14 }}>
              <Last10Chart log={detail.game_log} line={detail.pick.line} side={detail.pick.side} />
              <section data-testid="streak-scorecard" aria-label="Five-filter scorecard">
                <h3 style={{ ...label, margin: '0 0 8px' }}>Five filters <span className="mono" style={{ textTransform: 'none', letterSpacing: 0 }}>· bar at {Math.round(PASS_RATE * 100)}%</span></h3>
                <BreakdownBars items={scorecardItems(detail.pick)} scale={{ max: 1 }} threshold={{ value: PASS_RATE, label: '90% bar' }} />
              </section>
              <SeasonLogChart log={detail.game_log} line={detail.pick.line} pick={detail.pick} />
              <LadderChart ladder={detail.ladder} />
              <MatchupTable detail={detail} />
            </div>
          )}
        </DialogPanel>
      </div>
    </Dialog>
  );
}
