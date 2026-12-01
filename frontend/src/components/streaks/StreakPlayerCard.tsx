'use client';

import { useEffect, useState } from 'react';
import { Dialog, DialogBackdrop, DialogPanel, DialogTitle } from '@headlessui/react';
import { AlertTriangle, X } from 'lucide-react';
import { fetchStreakPick, StreakApiError, type StreakPick, type StreakPickDetail } from '@/lib/api/streaks';
import { fmtOdds } from '@/lib/yetai-format';
import { useStreakLeague } from '@/lib/streakLeague';
import { EDGE_NOTE, EDGE_TITLE, PASS_RATE, RESULT_TEXT, bookLabel, edgeSentence, edgeWithheld, fmtShortDate, filterChip, isNeutralVenue, movedLine, nearMissText, resultText, warningText, withdrawnBanner } from '@/lib/streakDisplay';
import BreakdownBars, { type BreakdownItem } from '@/components/yetai/BreakdownBars';
import GambleItButton from '@/components/yetai/GambleItButton';
import PlayerHeadshot from '@/components/yetai/PlayerHeadshot';
import { TeamGlyph } from '@/components/yetai/primitives';
import { defenseLine } from './card/chartData';
import { LadderChart, Last10Chart, SeasonLogChart } from './card/Charts';

export interface StreakPlayerCardProps {
  pickId: number | null;
  initialPick?: StreakPick | null;
  onClose: () => void;
  showGamble?: boolean;
  /** Board is on a past date: an ungraded pick shows "Pending". */
  isPast?: boolean;
}

const label = { fontSize: 11, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-3)' } as const;

function Skeleton({ h }: { h: number }) {
  return <div aria-hidden style={{ height: h, borderRadius: 8, background: 'var(--surface-2)' }} />;
}

export function scorecardItems(pick: StreakPick): BreakdownItem[] {
  const toItem = (f: StreakPick['filters'][number]): BreakdownItem => {
    const c = filterChip(f, pick.defense, pick.is_home);
    const off = c.tone === 'off' || f.rate == null;
    const tone = c.tone === 'pass' ? 'pass' : c.tone === 'near' ? 'near' : 'neutral';
    const sampleRate = `${c.sample} · ${c.rateText}`;
    let rightText = sampleRate;
    let barStyle: BreakdownItem['barStyle'];
    if (off) { rightText = 'off'; barStyle = 'none'; }
    else if (c.tone === 'low') { rightText = `${sampleRate} · need ${f.min_games}`; barStyle = 'hatch'; }
    else if (c.tone === 'fallback') { rightText = `${sampleRate} · vs team (fallback) · can't qualify`; barStyle = 'hatch'; }
    return {
      key: f.key,
      label: f.label,
      sublabel: f.note ?? (isNeutralVenue(f, pick.is_home) ? 'neutral site' : undefined),
      profit: 0,
      value: off ? 0 : (f.rate ?? 0),
      tone,
      barStyle,
      ariaLabel: c.ariaLabel,
      rightText,
    };
  };
  return pick.filters.map(toItem);
}

function Header({ pick, showGamble, isPast }: { pick: StreakPick; showGamble?: boolean; isPast?: boolean }) {
  const league = useStreakLeague();
  const better = pick.best_price != null && pick.price != null && pick.best_price > pick.price;
  const tip = pick.tip_time ? league.fmtTip(pick.tip_time) : '';
  const miss = pick.tier === 'near_miss' ? nearMissText(pick, league.explainLowSample) : '';
  const withdrawn = !!pick.withdrawn_reason;
  const moved = movedLine(pick);
  const canGamble = !!showGamble && !withdrawn && !pick.result && pick.price != null && moved?.kind !== 'line';
  const edge = withdrawn ? edgeWithheld(pick) : pick.price != null ? edgeSentence(pick) : '';
    const warn = { display: 'inline-flex', gap: 5, alignItems: 'center', color: 'var(--warn)' } as const;
  return (
    <div style={{ display: 'grid', gap: 6 }}>
      {withdrawn ? (
        <div role="status" data-testid="streak-card-withdrawn" style={{ display: 'flex', gap: 8, alignItems: 'flex-start', padding: '8px 12px', marginRight: 36, borderRadius: 8, background: 'var(--loss-soft)', border: '1px solid color-mix(in oklab, var(--loss) 45%, var(--border))', color: 'var(--text)', fontSize: 14, fontWeight: 600 }}>
          <AlertTriangle size={16} aria-hidden style={{ color: 'var(--loss)', flexShrink: 0 }} />
          <span style={{ minWidth: 0 }}>
            {withdrawnBanner(pick.withdrawn_reason as string)}
            <span style={{ fontWeight: 400, color: 'var(--text-3)' }}> · no longer a live pick</span>
          </span>
        </div>
      ) : null}
      <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
        <PlayerHeadshot playerId={pick.player_id} url={league.headshot === 'url' ? pick.headshot_url ?? null : undefined} name={pick.player_name} size={40} />
        <DialogTitle as="h2" style={{ margin: 0, fontSize: 19, fontWeight: 600, color: 'var(--text)', display: 'flex', gap: 8, alignItems: 'center', minWidth: 0 }}>
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{pick.player_name}</span>
          <TeamGlyph abbr={pick.team_abbr} league={league.glyphLeague} size={18} />
        </DialogTitle>
        {canGamble ? (
          <div style={{ marginLeft: 'auto', flexShrink: 0 }}>
            <GambleItButton legs={[league.gamble(pick)]} />
          </div>
        ) : null}
      </div>
      <div className="mono" style={{ fontSize: 14, color: 'var(--text-2)' }}>
        <span data-testid="streak-card-prop" style={{ fontSize: 18, fontWeight: 600, color: withdrawn ? 'var(--text-3)' : 'var(--text)', textDecoration: withdrawn ? 'line-through' : undefined }}>{league.propText(pick)}</span>
        {' · '}
        {pick.price != null ? `${fmtOdds(pick.price)}${pick.book ? ` ${bookLabel(pick.book)}` : ''}` : <span data-testid="streak-card-noprice">No price</span>}
        {moved ? <> · <span data-testid="streak-card-moved" className={moved.kind === 'line' ? 'sb-moved is-line' : undefined} style={moved.kind === 'line' ? { display: 'inline-block', marginTop: 0, fontSize: 13 } : { color: 'var(--text-3)', whiteSpace: 'nowrap' }} title="The line and price have moved since this pick was published">{moved.text}</span></> : null}
        {better ? <span style={{ color: 'var(--text-3)', whiteSpace: 'nowrap' }}> · best {fmtOdds(pick.best_price as number)} {bookLabel(pick.best_book)}</span> : null}
      </div>
      <div style={{ display: 'flex', gap: '4px 10px', flexWrap: 'wrap', alignItems: 'center', fontSize: 12.5, color: 'var(--text-2)' }}>
        <span className={`badge ${pick.tier === 'qualified' && !withdrawn ? 'badge-ai' : 'badge-pending'}`} data-testid="streak-card-tier" style={withdrawn ? { opacity: 0.7 } : undefined}>
          {withdrawn ? `was ${pick.tier === 'qualified' ? 'Qualified' : 'Near miss'}` : pick.tier === 'qualified' ? 'Qualified' : pick.tier === 'none' ? 'Below the bar' : 'Near miss'}
        </span>
        {miss ? <span style={warn}><AlertTriangle size={13} aria-hidden />{miss}</span> : null}
        {pick.warnings.map((w) => <span key={w} style={warn}><AlertTriangle size={13} aria-hidden />{warningText(w, league.copy.startWord)}</span>)}
        {pick.result ? <span data-testid="streak-card-result" className={`badge ${pick.result === 'hit' ? 'badge-win' : pick.result === 'miss' ? 'badge-loss' : 'badge-pending'}`}>{resultText(pick)}</span> : isPast ? <span data-testid="streak-card-result" className="badge badge-pending">Pending</span> : null}
        {pick.matchup_player ? (
          <span>vs {pick.matchup_player.name}{pick.matchup_player.source === 'projected' ? <span style={{ color: 'var(--text-3)' }}> · projected</span> : null}</span>
        ) : null}
        <span className="mono" style={{ color: 'var(--text-3)' }}>{pick.position ? `${pick.position} · ` : ''}{pick.matchup}{tip ? ` · ${tip}` : ''}</span>
      </div>
      {defenseLine(pick) ? <div data-testid="streak-card-defense" className="mono" style={{ fontSize: 12.5, color: 'var(--text-2)' }}>{defenseLine(pick)}</div> : null}
      {edge ? (
        <div data-testid="streak-card-edge" title={EDGE_TITLE} style={{ fontSize: 12.5, color: withdrawn ? 'var(--text-3)' : 'var(--text-2)' }}>
          <span className="mono">{edge}</span>
          {withdrawn ? null : <div style={{ color: 'var(--text-3)', fontSize: 11.5, marginTop: 2 }}>{EDGE_NOTE}</div>}
        </div>
      ) : null}
    </div>
  );
}

/** Week-league head-to-head: "Games vs PHI" with season/week, value, snap share and result; no minutes columns. */
function OpponentGamesTable({ detail }: { detail: StreakPickDetail }) {
  const league = useStreakLeague();
  const opp = detail.pick.opponent_abbr;
  const rows = detail.matchup_games;
  return (
    <section data-testid="streak-matchup" aria-label={`Games vs ${opp}`}>
      <h3 style={{ ...label, margin: '0 0 8px' }}>{league.copy.matchupTitle.replace('opponent', opp)}</h3>
      {rows.length ? (
        <div className="data-table-wrap">
          <table className="data-table sb-matchup sb-matchup-opp">
            <thead><tr><th>Game</th><th className="text-right" style={{ whiteSpace: 'nowrap' }}>{league.marketShort[detail.pick.market] ?? detail.pick.market_label}</th><th className="text-right">Snap %</th><th>Result</th></tr></thead>
            <tbody>
              {rows.map((g) => (
                <tr key={`${g.date}-${g.opponent_abbr}`}>
                  <td className="mono">{fmtShortDate(g.date)} · {g.season}{g.week != null ? ` W${g.week}` : ''}</td>
                  <td className="mono text-right">{g.value}</td>
                  <td className="mono text-right">{g.snap_pct != null ? `${Math.round(g.snap_pct * 100)}%` : '—'}</td>
                  <td>{g.result ? <span className={`badge ${g.result === 'hit' ? 'badge-ai' : 'badge-pending'}`}>{RESULT_TEXT[g.result]}</span> : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="dim" data-testid="streak-matchup-empty" style={{ fontSize: 13 }}>No previous games against {opp}</p>
      )}
    </section>
  );
}

function MatchupTable({ detail }: { detail: StreakPickDetail }) {
  const league = useStreakLeague();
  const rows = detail.matchup_games;
  const pos = detail.pick.filters.find((f) => f.key === 'position');
  const fallback = pos?.status === 'fallback';
  const starter = detail.pick.matchup_player?.name;
  return (
    <section data-testid="streak-matchup" aria-label="Matchup games">
      <h3 style={{ ...label, margin: '0 0 8px' }}>{league.copy.matchupTitle}</h3>
      {fallback ? (
        <p data-testid="streak-matchup-fallback" style={{ fontSize: 12.5, color: 'var(--text-2)', margin: '0 0 8px' }}>
          {rows.length} game{rows.length === 1 ? '' : 's'} vs {starter ?? 'the projected starter'}, so the position filter used {pos?.games} games vs {detail.pick.opponent_abbr}.
          {rows.length ? ` These are the ${rows.length} game${rows.length === 1 ? '' : 's'} vs ${starter ?? 'the starter'}:` : ''}
        </p>
      ) : null}
      {rows.length ? (
        <div className="data-table-wrap">
          <table className="data-table sb-matchup">
            <thead>
              <tr><th>Date</th><th>Opp</th><th className="text-right">{detail.pick.market_label}</th>{league.logColumns.minutes ? <><th className="text-right">Min</th><th className="text-right">Opp min</th></> : null}{league.logColumns.snapPct ? <th className="text-right">Snap %</th> : null}<th>Result</th></tr>
            </thead>
            <tbody>
              {rows.map((g) => (
                <tr key={`${g.date}-${g.opponent_abbr}`}>
                  <td className="mono">{fmtShortDate(g.date)}</td>
                  <td>{g.opponent_abbr}</td>
                  <td className="mono text-right">{g.value}</td>
                  {league.logColumns.minutes ? <><td className="mono text-right">{g.minutes != null ? Math.round(g.minutes) : '—'}</td>
                  <td className="mono text-right">{g.opponent_player_minutes != null ? Math.round(g.opponent_player_minutes) : '—'}</td></> : null}
                  {league.logColumns.snapPct ? <td className="mono text-right">{g.snap_pct != null ? `${Math.round(g.snap_pct * 100)}%` : '—'}</td> : null}
                  <td>{g.result ? <span className={`badge ${g.result === 'hit' ? 'badge-ai' : 'badge-pending'}`}>{RESULT_TEXT[g.result]}</span> : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        fallback ? null : <p className="dim" style={{ fontSize: 13 }}>No games against this matchup starter yet.</p>
      )}
    </section>
  );
}

export default function StreakPlayerCard({ pickId, initialPick, onClose, showGamble, isPast }: StreakPlayerCardProps) {
  const league = useStreakLeague();
  const [detail, setDetail] = useState<StreakPickDetail | null>(null);
  const [error, setError] = useState<StreakApiError | Error | null>(null);

  useEffect(() => {
    if (pickId == null) return;
    let cancelled = false;
    setDetail(null);
    setError(null);
    fetchStreakPick(pickId, league.apiBase)
      .then((d) => { if (!cancelled) setDetail(d); })
      .catch((e: Error) => { if (!cancelled) setError(e); });
    return () => { cancelled = true; };
  }, [pickId, league.apiBase]);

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
          {pick ? <div style={{ paddingRight: 36 }}><Header pick={pick} showGamble={showGamble} isPast={isPast} /></div> : (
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
            <div data-testid="streak-card-body" data-muted={pick?.withdrawn_reason ? 'true' : undefined}
              style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 22, marginTop: 14, ...(pick?.withdrawn_reason ? { opacity: 0.5, filter: 'saturate(0.25)' } : null) }}>
              <Last10Chart log={detail.game_log} line={detail.pick.line} side={detail.pick.side} filter={detail.pick.filters.find((f) => f.key === 'l10')} market={detail.pick.market} />
              <section data-testid="streak-scorecard" aria-label="Five-filter scorecard">
                <h3 style={{ ...label, margin: '0 0 8px' }}>Five filters <span className="mono" style={{ textTransform: 'none', letterSpacing: 0 }}>· bar at {Math.round(PASS_RATE * 100)}%</span></h3>
                <BreakdownBars items={scorecardItems(detail.pick)} scale={{ max: 1 }} threshold={{ value: PASS_RATE, label: '90% bar' }} />
              </section>
              <SeasonLogChart log={detail.game_log} line={detail.pick.line} pick={detail.pick} market={detail.pick.market} />
              <LadderChart ladder={detail.ladder} side={detail.pick.side} market={detail.pick.market} />
              {league.logColumns.minutes ? <MatchupTable detail={detail} /> : <OpponentGamesTable detail={detail} />}
            </div>
          )}
        </DialogPanel>
      </div>
    </Dialog>
  );
}
