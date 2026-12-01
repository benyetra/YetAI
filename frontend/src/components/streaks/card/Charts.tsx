'use client';

import { useState } from 'react';
import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { StreakGameLogEntry, StreakLadderStep, StreakPick } from '@/lib/api/streaks';
import { PASS_RATE } from '@/lib/streakDisplay';
import ChartFrame, { Legend, usePrefersReducedMotion } from './ChartFrame';
import {
  TONE_FILL, seasonFilterOptions, barFill, highlightCount, ladderRows, last10Rows, seasonRows,
  type GameRow, type SeasonFilterKey,
} from './chartData';

const AXIS = { fill: 'var(--text-3)', fontSize: 10, fontFamily: 'var(--mono)' } as const;
const LINE_COLOR = 'var(--text)';

function Tip({ active, payload }: { active?: boolean; payload?: { payload: { text: string } }[] }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="mono" style={{ background: 'var(--surface-2)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '6px 8px', fontSize: 12, color: 'var(--text)' }}>
      {payload[0].payload.text}
    </div>
  );
}

function GameBars({
  rows, line, width, height = 200, readoutSet, animate,
}: {
  rows: GameRow[]; line: number; width?: number; height?: number; readoutSet: (i: number) => void; animate: boolean;
}) {
  return (
    <div style={{ width: width ?? '100%', height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} margin={{ top: 14, right: 8, bottom: 0, left: -18 }} barCategoryGap="18%">
          <XAxis dataKey="tick" tick={rows.length > 14 ? false : AXIS} tickLine={false} axisLine={{ stroke: 'var(--surface-3)' }} interval={0}
            tickFormatter={(v: string) => v} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} allowDecimals={false} domain={[0, (max: number) => Math.max(max, Math.ceil(line) + 2)]} />
          <Tooltip content={<Tip />} cursor={{ fill: 'rgba(255,255,255,0.05)' }} isAnimationActive={false} />
          <ReferenceLine y={line} stroke={LINE_COLOR} strokeDasharray="4 3" strokeOpacity={0.8}
            label={{ value: String(line), position: 'insideTopRight', fill: 'var(--text)', fontSize: 11, fontFamily: 'var(--mono)' }} />
          <Bar dataKey="value" isAnimationActive={animate} radius={[2, 2, 0, 0]} onClick={(_d, i) => readoutSet(i)} cursor="pointer">
            {rows.map((r) => (
              <Cell key={r.key} fill={barFill(r)} fillOpacity={r.excluded ? 0.35 : r.highlighted ? 1 : 0.22} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

const HIT_LEGEND = [
  { color: 'var(--accent)', label: 'Hit' },
  { color: 'var(--text-4)', label: 'Miss' },
  { color: LINE_COLOR, label: 'Line', line: true },
];

export function Last10Chart({ log, line }: { log: StreakGameLogEntry[]; line: number }) {
  const rows = last10Rows(log);
  const [sel, setSel] = useState<number | null>(null);
  const reduced = usePrefersReducedMotion();
  const hits = rows.filter((r) => r.result === 'hit').length;
  return (
    <ChartFrame title={`Last ${rows.length || 10} games`} testId="streak-last10" readout={sel != null ? rows[sel]?.text ?? null : null}
      legend={<Legend items={HIT_LEGEND} />} rows={rows.map((r) => ({ label: r.date, text: r.text }))}>
      {rows.length ? (
        <>
          <GameBars rows={rows} line={line} readoutSet={setSel} animate={!reduced} />
          <span className="sr-only" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0,0,0,0)' }}>{hits} of {rows.length} games cleared the line</span>
        </>
      ) : (
        <p className="dim" style={{ fontSize: 13 }}>No games yet.</p>
      )}
    </ChartFrame>
  );
}

const BAR_PX = 16;

export function SeasonLogChart({ log, line, pick }: { log: StreakGameLogEntry[]; line: number; pick: Pick<StreakPick, 'filters' | 'matchup_player'> }) {
  const options = seasonFilterOptions(pick, log);
  const [filter, setFilter] = useState<SeasonFilterKey>('all');
  const [sel, setSel] = useState<number | null>(null);
  const reduced = usePrefersReducedMotion();
  const rows = seasonRows(log, filter);
  const behind = highlightCount(rows);
  const counted = rows.filter((r) => !r.excluded).length;
  return (
    <ChartFrame title="Season game log" testId="streak-season" readout={sel != null ? rows[sel]?.text ?? null : null}
      legend={<Legend items={[...HIT_LEGEND, { color: 'var(--text-4)', label: 'Under 10 min (greyed)' }]} />}
      controls={
        <div style={{ marginBottom: 8 }}>
          <div role="group" aria-label="Highlight games" data-testid="streak-season-toggles"
            style={{ display: 'flex', flexWrap: 'nowrap', overflowX: 'auto', gap: 2, padding: 2, borderRadius: 8, background: 'var(--surface-2)', border: '1px solid var(--border)', width: 'fit-content', maxWidth: '100%', scrollbarWidth: 'none' }}>
            {options.map((f) => (
              <button key={f.key} type="button" aria-pressed={filter === f.key} data-testid={`streak-season-toggle-${f.key}`}
                onClick={() => setFilter(f.key)}
                style={{ flex: '0 0 auto', whiteSpace: 'nowrap', border: 0, borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
                  background: filter === f.key ? 'var(--accent)' : 'transparent', color: filter === f.key ? '#fff' : 'var(--text-2)' }}>
                {f.label} <span className="mono" style={{ opacity: 0.75, marginLeft: 2 }}>{f.count}</span>
              </button>
            ))}
          </div>
          <div className="mono" style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 6 }}>
            {filter === 'all' ? `${counted} games` : `${behind} of ${counted} games highlighted`}
          </div>
        </div>
      }
      rows={rows.map((r, i) => ({ label: `${i + 1}`, text: r.text }))}>
      {rows.length ? (
        <div data-testid="streak-season-scroll" style={{ overflowX: 'auto', maxWidth: '100%' }}>
          <GameBars rows={rows} line={line} width={Math.max(rows.length * BAR_PX, 280)} height={220} readoutSet={setSel} animate={!reduced} />
        </div>
      ) : (
        <p className="dim" style={{ fontSize: 13 }}>No games logged yet.</p>
      )}
    </ChartFrame>
  );
}

export function LadderChart({ ladder }: { ladder: StreakLadderStep[] }) {
  const rows = ladderRows(ladder);
  const [sel, setSel] = useState<number | null>(null);
  const reduced = usePrefersReducedMotion();
  const data = rows.map((r) => ({ ...r, pct: r.rate == null ? null : Math.round(r.rate * 100) }));
  return (
    <ChartFrame title="Line ladder" testId="streak-ladder" readout={sel != null ? rows[sel]?.text ?? null : null}
      legend={<Legend items={[{ color: 'var(--win)', label: '≥ 90%' }, { color: 'var(--warn)', label: '80–90%' }, { color: 'var(--text-3)', label: '< 80%' }, { color: LINE_COLOR, label: '90% bar', line: true }]} />}
      rows={rows.map((r) => ({ label: String(r.line), text: r.text }))}>
      {rows.length ? (
        <div>
          <div style={{ height: 190 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 14, right: 8, bottom: 0, left: -18 }} barCategoryGap="18%">
              <XAxis dataKey="label" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--surface-3)' }} interval={0} />
              <YAxis tick={AXIS} tickLine={false} axisLine={false} domain={[0, 100]} ticks={[0, 50, 90, 100]} unit="%" />
              <Tooltip content={<Tip />} cursor={{ fill: 'rgba(255,255,255,0.05)' }} isAnimationActive={false} />
              <ReferenceLine y={PASS_RATE * 100} stroke={LINE_COLOR} strokeDasharray="4 3" strokeOpacity={0.8}
                label={{ value: '90%', position: 'insideTopRight', fill: 'var(--text)', fontSize: 11, fontFamily: 'var(--mono)' }} />
              <Bar dataKey="pct" isAnimationActive={!reduced} radius={[2, 2, 0, 0]} onClick={(_d, i) => setSel(i)} cursor="pointer"
                label={{ position: 'top', fill: 'var(--text-2)', stroke: 'none', fontSize: 10, fontFamily: 'var(--mono)', formatter: (v: unknown) => (v == null ? '—' : `${v}%`) }}>
                {data.map((r) => (
                  <Cell key={r.key} fill={TONE_FILL[r.tone]} stroke={r.today ? 'var(--text)' : 'none'} strokeWidth={r.today ? 2 : 0} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          </div>
          <div className="mono" aria-hidden style={{ display: 'flex', marginLeft: 26, marginRight: 8, fontSize: 10, color: 'var(--text-3)' }}>
            {rows.map((r) => (
              <span key={r.key} style={{ flex: 1, textAlign: 'center', fontWeight: r.today ? 700 : 400, color: r.today ? 'var(--text)' : undefined }}>
                {r.price ?? '—'}
              </span>
            ))}
          </div>
        </div>
      ) : (
        <p className="dim" style={{ fontSize: 13 }}>No ladder data.</p>
      )}
    </ChartFrame>
  );
}
