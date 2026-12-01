'use client';

import { AlertTriangle } from 'lucide-react';
import type { StreakPick } from '@/lib/api/streaks';
import { bookLabel, filterChip, nearMissText, propLabel, warningText, withdrawnText } from '@/lib/streakDisplay';
import { fmtOdds } from '@/lib/yetai-format';
import { fmtEtTip } from '@/lib/easternDate';
import { gamblyLegFromProp } from '@/lib/gambly';
import PlayerHeadshot from '@/components/yetai/PlayerHeadshot';
import GambleItButton from '@/components/yetai/GambleItButton';
import { TeamGlyph } from '@/components/yetai/primitives';

const RESULT_TEXT = { hit: 'Hit', miss: 'Miss', push: 'Push' } as const;

export default function StreakRow({
  pick,
  isPast,
  onOpen,
}: {
  pick: StreakPick;
  isPast: boolean;
  onOpen: (pick: StreakPick) => void;
}) {
  const withdrawn = !!pick.withdrawn_reason;
  const betterBest =
    pick.best_price != null && pick.price != null && pick.best_price > pick.price
      ? pick
      : null;
  const missText = pick.tier === 'near_miss' ? nearMissText(pick) : '';
  const warning = pick.warnings[0];
  return (
    <li className={`sb-row${withdrawn ? ' is-withdrawn' : ''}`} data-testid="streak-row">
      <div className="sb-who">
        <PlayerHeadshot playerId={pick.player_id} name={pick.player_name} size={40} />
        <div style={{ minWidth: 0 }}>
          <button type="button" className="sb-open" onClick={() => onOpen(pick)} aria-label={`Open ${pick.player_name}, ${propLabel(pick)}`}>
            <span className="sb-name">{pick.player_name}</span>
          </button>
          <div className="sb-sub">
            <TeamGlyph abbr={pick.team_abbr} league="NBA" size={16} />
            <span className="mono">{pick.matchup}</span>
            {pick.tip_time ? <span className="mono">· {fmtEtTip(pick.tip_time)}</span> : null}
          </div>
        </div>
      </div>
      <div className="sb-prop">{propLabel(pick)}</div>
      <div className="sb-pricebox">
        <span className="sb-price">{pick.price != null ? fmtOdds(pick.price) : '—'}</span>
        {pick.book ? <span className="sb-book">{bookLabel(pick.book)}</span> : null}
        {betterBest ? (
          <span className="sb-best">best {fmtOdds(betterBest.best_price as number)} {bookLabel(betterBest.best_book)}</span>
        ) : null}
      </div>
      <div className="sb-chips" role="group" aria-label="Filter hit rates">
        {pick.filters.map((f) => {
          const c = filterChip(f);
          return (
            <span key={f.key} className={`sb-chip t-${c.tone}`} title={c.title} aria-label={c.ariaLabel} tabIndex={0} role="img">
              <span className="sb-chip-label">{c.label}</span>
              <span className="sb-chip-val">
                {c.icon ? <span aria-hidden>{c.icon}</span> : null}
                {c.value}
              </span>
            </span>
          );
        })}
      </div>
      <div className="sb-edge" title="Model hit rate minus implied probability">
        {pick.edge != null ? `${pick.edge >= 0 ? '+' : ''}${pick.edge.toFixed(1)} pts` : ''}
      </div>
      <div className="sb-actions">
        {isPast && pick.result ? (
          <span className={`sb-result r-${pick.result}`}>
            {RESULT_TEXT[pick.result]}
            {pick.actual_value != null ? ` · ${pick.actual_value}` : ''}
          </span>
        ) : null}
        {!isPast && !withdrawn ? (
          <GambleItButton
            legs={[gamblyLegFromProp({ player: pick.player_name, side: pick.side, line: pick.line, market: pick.market, price: pick.price, book: pick.book })]}
          />
        ) : null}
      </div>
      {warning && !withdrawn ? (
        <div className="sb-warn sb-detail" style={{ color: 'var(--warn)' }} title={warningText(warning)}>
          <AlertTriangle size={13} aria-hidden /> {warningText(warning)}
        </div>
      ) : null}
      {withdrawn ? <div className="sb-detail">Withdrawn: {withdrawnText(pick.withdrawn_reason as string)}</div> : null}
      {missText && !withdrawn ? <div className="sb-detail">Near miss: {missText}</div> : null}
    </li>
  );
}
