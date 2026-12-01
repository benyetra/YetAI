'use client';

import { AlertTriangle, ChevronRight } from 'lucide-react';
import type { StreakPick } from '@/lib/api/streaks';
import { EDGE_TITLE, bookLabel, edgeBreakdown, filterChip, fmtEdge, movedLine, nearMissText, resultText, warningText, withdrawnBanner } from '@/lib/streakDisplay';
import { fmtOdds } from '@/lib/yetai-format';
import { useStreakLeague } from '@/lib/streakLeague';
import PlayerHeadshot from '@/components/yetai/PlayerHeadshot';
import GambleItButton from '@/components/yetai/GambleItButton';
import { TeamGlyph } from '@/components/yetai/primitives';

export default function StreakRow({
  pick,
  isPast,
  onOpen,
}: {
  pick: StreakPick;
  isPast: boolean;
  onOpen: (pick: StreakPick) => void;
}) {
  const league = useStreakLeague();
  const propText = league.propText(pick);
  const withdrawn = !!pick.withdrawn_reason;
  const moved = movedLine(pick);
  const hasPrice = pick.price != null;
  const breakdown = hasPrice ? edgeBreakdown(pick) : '';
  const betterBest =
    pick.best_price != null && pick.price != null && pick.best_price > pick.price
      ? pick
      : null;
  const missText = pick.tier === 'near_miss' ? nearMissText(pick, league.explainLowSample) : '';
  const warnings = pick.warnings.map((w) => warningText(w, league.copy.startWord)).join(' · ');
  const chips = pick.filters.map((f) => filterChip(f, pick.defense, pick.is_home));
  const summaryId = `sb-sum-${pick.id}`;
  return (
    // The whole row opens the card for pointer users; keyboard users get the one name button (a single tab stop).
    <li
      className={`sb-row${withdrawn ? ' is-withdrawn' : ''}${league.slateUnit === 'week' ? ' sb-row-wk' : ''}`}
      data-testid="streak-row"
      onClick={(e) => { if (!(e.target as HTMLElement).closest('a,button')) onOpen(pick); }}
    >
      <div className="sb-who">
        <PlayerHeadshot playerId={pick.player_id} url={league.headshot === 'url' ? pick.headshot_url ?? null : undefined} name={pick.player_name} size={40} />
        <div style={{ minWidth: 0 }}>
          <button type="button" className="sb-open" data-pick-open={pick.id} onClick={() => onOpen(pick)} aria-label={`Open ${pick.player_name}, ${propText}`} aria-describedby={summaryId}>
            <span className="sb-name" title={pick.player_name}>{pick.player_name}</span>
          </button>
          <div className={`sb-sub${league.slateUnit === 'week' ? ' sb-sub-wrap' : ''}`} title={`${pick.position ? `${pick.position} · ` : ''}${pick.matchup}${pick.tip_time ? ` · ${league.fmtTip(pick.tip_time)}` : ''}`}>
            <TeamGlyph abbr={pick.team_abbr} league={league.glyphLeague} size={16} />
            <span className="mono">{pick.position ? `${pick.position} · ` : ''}{pick.matchup}</span>
            {pick.tip_time ? (league.slateUnit === 'week'
              ? <span className="mono sb-kick"><span className="sb-kick-dot">· </span>{league.fmtTip(pick.tip_time)}</span>
              : <span className="mono">· {league.fmtTip(pick.tip_time)}</span>) : null}
          </div>
        </div>
      </div>
      <div className="sb-prop">
        <span className="sb-prop-old">{propText}</span>
        {moved ? <span className={`sb-moved${moved.kind === 'line' ? ' is-line' : ''}`} data-testid="streak-row-moved" title="The line and price have moved since this pick was published">{moved.text}</span> : null}
      </div>
      <div className="sb-pricebox">
        {hasPrice ? <span className="sb-price">{fmtOdds(pick.price as number)}</span> : <span className="sb-price sb-noprice" data-testid="streak-row-noprice">No price</span>}
        {pick.book ? <span className="sb-book">{bookLabel(pick.book)}</span> : null}
        <span className="sb-best">
          {betterBest ? <><span className="sb-best-label">Best</span> {fmtOdds(betterBest.best_price as number)} {bookLabel(betterBest.best_book)}</> : null}
        </span>
      </div>
      <span id={summaryId} className="sr-only">{chips.map((c) => c.ariaLabel).join('. ')}</span>
      <div className="sb-chips" aria-hidden="true">
        {chips.map((c, i) => (
          <span key={pick.filters[i].key} className={`sb-chip t-${withdrawn ? 'off is-void' : c.tone}${!withdrawn && pick.tier === 'near_miss' && c.tone !== 'pass' ? ' is-short' : ''}`} title={c.title}>
            <span className="sb-chip-label">{c.label}</span>
            <span className="sb-chip-val">
              {c.icon && !withdrawn ? <span aria-hidden>{c.icon}</span> : null}
              {c.value}
            </span>
            <span className={`sb-chip-n${c.marked ? ' is-marked' : ''}`}>{c.sample}</span>
          </span>
        ))}
      </div>
      <div className="sb-edge" title={withdrawn ? 'Edge not shown: pick withdrawn' : hasPrice ? EDGE_TITLE : 'no price'}>
        {withdrawn ? '—' : !hasPrice ? <span data-testid="streak-row-edge-na">n/a</span> : pick.edge != null ? (
          <>
            <span className="sb-edge-val"><span className="sb-edge-label">Edge </span>{fmtEdge(pick.edge)}</span>
            {breakdown ? <span className="sb-edge-parts" data-testid="streak-row-edge-parts">{breakdown.split(' · ').map((part, i) => <span key={part} className={i ? 'sb-edge-part2' : undefined}>{i ? <span className="sb-edge-sep"> · </span> : null}{part}</span>)}</span> : null}
            <span className="sr-only"> ({EDGE_TITLE})</span>
          </>
        ) : null}
      </div>
      <div className="sb-actions">
        {isPast && pick.result ? (
          <span className={`sb-result r-${pick.result}`}>
            {resultText(pick)}
          </span>
        ) : isPast ? (
          <span className="sb-result r-pending">Pending</span>
        ) : null}
        {!isPast && !withdrawn && hasPrice && moved?.kind !== 'line' ? (
          <GambleItButton
            legs={[league.gamble(pick)]}
          />
        ) : null}
        <ChevronRight size={18} className="sb-chev" aria-hidden />
      </div>
      {withdrawn ? (
        <div className="sb-detail"><span className="badge badge-loss" data-testid="streak-row-withdrawn">{withdrawnBanner(pick.withdrawn_reason as string)}</span></div>
      ) : (
        <>
          {missText ? <div className="sb-detail sb-warn sb-near"><AlertTriangle size={13} aria-hidden /> Near miss: {missText}</div> : null}
          {warnings ? (
            <div className="sb-detail sb-warn" title={warnings}>
              <AlertTriangle size={13} aria-hidden /> {warnings}
            </div>
          ) : null}
        </>
      )}
    </li>
  );
}
