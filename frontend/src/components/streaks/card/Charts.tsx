'use client';

import { useEffect, useRef, useState } from 'react';
import { Bar, BarChart, Cell, LabelList, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { StreakFilter, StreakGameLogEntry, StreakLadderStep, StreakPick } from '@/lib/api/streaks';
import { PASS_RATE, fmtRate } from '@/lib/streakDisplay';
import { useStreakLeague } from '@/lib/streakLeague';
import ChartFrame, { Legend, ScrollRegion, usePrefersReducedMotion } from './ChartFrame';
import {
  MIN_BAR_PX, tdTitle, TONE_FILL, seasonFilterOptions, seasonSummary, barFill, highlightCount, ladderRows, last10Rows, seasonRows,
  type GameRow, type SeasonFilterKey,
} from './chartData';

const AXIS = { fill: 'var(--text-3)', fontSize: 10, fontFamily: 'var(--mono)' } as const;
const LINE_COLOR = 'var(--text)';

/** Tooltip content; also pushes the active bar's text into the readout so hover and keyboard focus update it, not only click. */
function Tip({ active, payload, onActive }: { active?: boolean; payload?: { payload: { text: string } }[]; onActive?: (text: string) => void }) {
  const text = active && payload?.length ? payload[0].payload.text : null;
  useEffect(() => { if (text && onActive) onActive(text); }, [text, onActive]);
  // On a phone the floating tooltip clips inside the scrolling chart: the readout under the chart carries the value instead.
  if (!text || (typeof window !== 'undefined' && window.matchMedia?.('(max-width: 640px)').matches)) return null;
  return (
    <div className="mono" style={{ background: 'var(--surface-2)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '6px 8px', fontSize: 12, color: 'var(--text)' }}>
      {text}
    </div>
  );
}

const HATCH_ID = 'streak-hatch';

const yMaxOf = (rows: GameRow[], line: number) => Math.max(...rows.map((r) => r.value), Math.ceil(line) + 2);

/** Values axis for the sideways-scrolling log: same height, margins and domain as the bars, so ticks line up and stay put while the bars scroll. */
function YAxisColumn({ rows, line, height, top }: { rows: GameRow[]; line: number; height: number; top: number }) {
  return (
    <div aria-hidden data-testid="streak-season-yaxis" style={{ width: 32, height, flex: '0 0 32px' }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} margin={{ top, right: 0, bottom: 0, left: 0 }}>
          <XAxis dataKey="key" height={30} tick={false} axisLine={false} tickLine={false} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} allowDecimals={false} domain={[0, yMaxOf(rows, line)]} width={32} />
          {/* recharts only lays out axes for a chart that has a series */}
          <Bar dataKey="value" fill="none" isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Vertical rule at the right edge of a season's span, labelled "2025-26 | 2026-27", kept inside the plot at both ends. */
type VB = { x?: number; y?: number; width?: number; height?: number };
/** Recharts can hand custom shapes NaN/undefined coordinates mid-layout; never let those reach SVG attributes. */
const fin = (...ns: unknown[]): boolean => ns.every((n) => typeof n === 'number' ? Number.isFinite(n) : Number.isFinite(Number(n)));
const CHAR_PX = 6.2;
function SeasonBoundary({ vb, from, to, left, right }: { vb?: VB; from: string; to: string; left: number; right: number }) {
  if (!vb || !fin(vb.x, vb.y, vb.width ?? 0, vb.height ?? 0)) return null;
  const x = (vb.x as number) + (vb.width ?? 0);
  const t = { ...AXIS, fontSize: 10 };
  const fx = Math.max(x - 5, left + from.length * CHAR_PX + 2);
  const tx = Math.min(x + 5, right - to.length * CHAR_PX - 2);
  // Two labels that would collide (boundary hugging an edge) go on separate rows.
  const clash = fx > tx - 4;
  if (!fin(x, fx, tx)) return null;
  return (
    <g data-testid="streak-season-boundary" aria-label={`Season boundary ${from} | ${to}`}>
      <line x1={x} x2={x} y1={(vb.y as number) - (clash ? 24 : 12)} y2={(vb.y as number) + (vb.height ?? 0)} stroke="var(--text-3)" strokeWidth={1} />
      <text x={fx} y={(vb.y as number) - (clash ? 14 : 3)} textAnchor="end" style={t}>{from}</text>
      <text x={tx} y={(vb.y as number) - 3} textAnchor="start" style={t}>{to}</text>
    </g>
  );
}

/** X tick that never leaves the plot: the first label starts at the left edge, the last ends at the right edge. */
function XTick({ x, y, payload, index, visibleTicksCount, ticks }: { x?: number; y?: number; payload?: { value: string }; index?: number; visibleTicksCount?: number; ticks: Map<string, string> }) {
  const last = (visibleTicksCount ?? 0) - 1;
  const anchor = index === 0 ? 'start' : index === last && last > 0 ? 'end' : 'middle';
  if (!fin(x, y)) return null;
  return <text className="recharts-cartesian-axis-tick-value" x={(x ?? 0) + (anchor === 'start' ? -6 : anchor === 'end' ? 6 : 0)} y={(y ?? 0) + 10} textAnchor={anchor} style={AXIS}>{ticks.get(payload?.value ?? '') ?? ''}</text>;
}

/** "0" above a zero-value bar, so a zero reads as a value and not as an axis mark. */
function ZeroLabel({ x, y, width, value }: { x?: number | string; y?: number | string; width?: number | string; value?: number | string }) {
  if (Number(value) !== 0 || !fin(x, y, width)) return null;
  return <text x={Number(x) + Number(width) / 2} y={Number(y) - 3} textAnchor="middle" data-testid="streak-zero-label" style={{ ...AXIS, fill: 'var(--text-2)' }}>0</text>;
}

function GameBars({
  rows, line, width, height = 200, readoutSet, animate, tickKey = 'tick', tickEvery = 0, yAxis = true, top = 14,
}: {
  rows: GameRow[]; line: number; width?: number | string; yAxis?: boolean; height?: number; readoutSet: (text: string) => void; animate: boolean;
  tickKey?: 'tick' | 'date'; tickEvery?: number; top?: number;
}) {
  const ticks = new Map(rows.map((r) => [r.key, (tickKey === 'date' ? r.wk : null) ?? r[tickKey]]));
  // Contiguous runs of one season: each gets a labelled span, the edge between two is the season boundary.
  const runs = rows.reduce<{ season: string; first: string; last: string }[]>((acc, r) => {
    const t = acc[acc.length - 1];
    if (t && t.season === r.season) t.last = r.key; else acc.push({ season: r.season, first: r.key, last: r.key });
    return acc;
  }, []);
  const multi = runs.length > 1;
  const yMax = yMaxOf(rows, line);
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => setW(el.clientWidth));
    ro.observe(el);
    setW(el.clientWidth);
    return () => ro.disconnect();
  }, []);
  // Plot edges inside this chart (matches the margins and y-axis width below).
  const plotLeft = yAxis ? 42 : 0;
  const plotRight = (w || 300) - 16;
  return (
    <div ref={ref} style={{ width: width ?? '100%', height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} margin={{ top, right: 16, bottom: 0, left: yAxis ? -18 : 0 }} barCategoryGap="18%">
          <defs>
            <pattern id={HATCH_ID} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="5" height="5" fill="var(--text-4)" />
              <line x1="0" y1="0" x2="0" y2="5" stroke="var(--surface)" strokeWidth="2" />
            </pattern>
          </defs>
          <XAxis dataKey="key" tick={<XTick ticks={ticks} />} tickLine={false} axisLine={{ stroke: 'var(--surface-3)' }} interval={tickEvery} />
          <YAxis hide={!yAxis} tick={AXIS} tickLine={false} axisLine={false} allowDecimals={false} domain={[0, yMax]} width={yAxis ? 60 : 0} />
          {multi ? runs.map((run, i) => (
            <ReferenceArea key={run.season} x1={run.first} x2={run.last} fill="var(--text)" fillOpacity={i % 2 === 0 ? 0.04 : 0} stroke="none" ifOverflow="visible"
              label={i < runs.length - 1 ? { content: (p: { viewBox?: unknown }) => <SeasonBoundary vb={p.viewBox as VB | undefined} from={run.season} to={runs[i + 1].season} left={plotLeft} right={plotRight} /> } : undefined} />
          )) : null}
          <Tooltip content={<Tip onActive={readoutSet} />} cursor={{ fill: 'rgba(255,255,255,0.05)' }} isAnimationActive={false} />
          <ReferenceLine y={line} stroke={LINE_COLOR} strokeDasharray="4 3" strokeOpacity={0.8} />
          <Bar dataKey="value" minPointSize={MIN_BAR_PX} isAnimationActive={animate} radius={[2, 2, 0, 0]} onClick={(_d, i) => readoutSet(rows[i].text)} cursor="pointer">
            {rows.map((r) => {
              // Dimmed (not behind the selected pill): ~35% opacity, hue kept; pushes keep their full outline.
              const o = r.highlighted ? 1 : 0.35;
              return r.excluded
                ? <Cell key={r.key} fill={`url(#${HATCH_ID})`} fillOpacity={o} stroke="var(--text-3)" strokeOpacity={o} strokeWidth={1} />
                : r.result === 'push'
                  // Push = outlined bar, no fill: it lands on the line and is not counted.
                  ? <Cell key={r.key} fill="none" stroke="var(--text-2)" strokeWidth={1.5} />
                  : <Cell key={r.key} fill={barFill(r)} fillOpacity={o} />;
            })}
            <LabelList dataKey="value" content={<ZeroLabel />} />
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

export function Last10Chart({ log, line, side = 'over', filter, market }: { log: StreakGameLogEntry[]; line: number; side?: 'over' | 'under'; market?: string; filter?: Pick<StreakFilter, 'hits' | 'games' | 'note'> }) {
  const league = useStreakLeague();
  const rows = last10Rows(log);
  const [sel, setSel] = useState<string | null>(null);
  const reduced = usePrefersReducedMotion();
  const counted = rows.filter((r) => !r.notCounted);
  // Title numbers come from the L10 filter itself (the same ones as the chip), never recounted from the bars.
  const games = filter && filter.games > 0 ? filter.games : counted.length;
  const hits = filter && filter.games > 0 ? filter.hits : counted.filter((r) => r.result === 'hit').length;
  const pushes = rows.filter((r) => r.result === 'push').length;
  const legend = [...HIT_LEGEND.slice(0, 2), ...(pushes ? [{ color: 'var(--text-2)', label: 'Push (not counted)', outline: true }] : []), ...(rows.some((r) => r.underMin) ? [{ color: 'var(--text-4)', label: league.copy.excludedLabel, hatch: true }] : []), lineLegend(line, market)];
  return (
    <ChartFrame title={market === 'anytime_td' ? tdTitle(hits, games || 10) : `Last ${games || 10} · ${hits} of ${games || 10} ${side} ${line}${pushes ? `, ${pushes} ${pushes === 1 ? 'push' : 'pushes'} not counted` : ''}`} note={filter?.note} testId="streak-last10" readout={sel}
      legend={<Legend items={legend} />} rows={rows.map((r) => ({ label: r.date, text: r.text }))}>
      {rows.length ? (
        <>
          <GameBars rows={rows} line={line} readoutSet={setSel} animate={!reduced} top={new Set(rows.map((r) => r.season)).size > 1 ? 26 : 14} />
          <span className="sr-only" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0,0,0,0)' }}>{hits} of {games} games cleared the line{pushes ? `, ${pushes} push not counted` : ''}</span>
        </>
      ) : (
        <p className="dim" style={{ fontSize: 13 }}>No games yet.</p>
      )}
    </ChartFrame>
  );
}

const BAR_PX = 22;

export function SeasonLogChart({ log, line, pick, market }: { log: StreakGameLogEntry[]; line: number; pick: Pick<StreakPick, 'filters' | 'matchup_player'>; market?: string }) {
  const league = useStreakLeague();
  const options = seasonFilterOptions(pick, log);
  const [filter, setFilter] = useState<SeasonFilterKey>('all');
  const [sel, setSel] = useState<string | null>(null);
  const reduced = usePrefersReducedMotion();
  const rows = seasonRows(log, filter);
  // A toggle scrolls to its first highlighted game (often an earlier season); "All" stays at the newest game.
  const firstIdx = filter === 'all' ? -1 : rows.findIndex((r) => r.highlighted);
  const firstHighlight = firstIdx >= 0 && rows.length ? firstIdx / rows.length : null;
  const behind = highlightCount(rows);
  const seasons = Array.from(new Set(rows.map((r) => r.season)));
  return (
    <ChartFrame title="Season game log" note={seasons.length > 1 ? seasons.join(' + ') : seasons[0]} testId="streak-season" readout={sel}
      legend={<Legend items={[...HIT_LEGEND.slice(0, 2), lineLegend(line, market), { color: 'var(--text-2)', label: 'Push', outline: true }, { color: 'var(--text-4)', label: league.copy.excludedLabel, hatch: true }]} />}
      controls={
        <div style={{ marginBottom: 8 }}>
          <ScrollRegion testId="streak-season-pills" label="Highlight filters (scrolls sideways)" scrollToEnd={false}>
          <div role="group" aria-label="Highlight games" data-testid="streak-season-toggles"
            style={{ display: 'flex', flexWrap: 'nowrap', gap: 2, padding: 2, borderRadius: 8, background: 'var(--surface-2)', border: '1px solid var(--border)', width: 'max-content', minWidth: '100%' }}>
            {options.map((f) => (
              <button key={f.key} type="button" aria-pressed={filter === f.key} data-testid={`streak-season-toggle-${f.key}`}
                onClick={() => setFilter(f.key)}
                style={{ flex: '0 0 auto', whiteSpace: 'nowrap', border: 0, borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
                  background: filter === f.key ? 'var(--accent)' : 'transparent', color: filter === f.key ? '#fff' : 'var(--text-2)' }}>
                {f.label} <span className="mono" style={{ opacity: 0.75, marginLeft: 2 }}>{f.count}{f.seasons > 1 ? ` · ${f.seasons} szn` : ''}</span>
              </button>
            ))}
          </div>
          </ScrollRegion>
          <div className="mono" style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 6 }}>
            <span data-testid="streak-season-summary">{seasonSummary(rows, league.copy.excludedSummary)}{filter === 'all' ? '' : ` · ${behind} highlighted`}</span>
          </div>
        </div>
      }
      rows={rows.map((r, i) => ({ label: `${i + 1}`, text: r.text }))}>
      {rows.length ? (
        <div style={{ display: 'flex', alignItems: 'flex-start' }}>
          <YAxisColumn rows={rows} line={line} height={220} top={seasons.length > 1 ? 26 : 14} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <ScrollRegion testId="streak-season-scroll" label="Season game log (scrolls sideways)" endKey={`${filter}-${rows.length}`} startFraction={firstHighlight}>
              {/* Fills the card when the bars fit; keeps BAR_PX per bar (and scrolls) when they don't. */}
              <GameBars rows={rows} line={line} yAxis={false} width={`max(100%, ${Math.max(rows.length * BAR_PX, 200)}px)`} height={220} readoutSet={setSel} animate={!reduced} top={seasons.length > 1 ? 26 : 14} tickKey="date" tickEvery={league.logTickEvery ?? (seasons.length > 1 ? 5 : 3)} />
              {seasons.length > 1 ? <span className="sr-only">Season boundary {seasons.join(' | ')}</span> : null}
            </ScrollRegion>
          </div>
        </div>
      ) : (
        <p className="dim" style={{ fontSize: 13 }}>No games logged yet.</p>
      )}
    </ChartFrame>
  );
}

/** Anytime TD has no real line (0.5 is "scored"), so its legend says "Scored" instead of "Line 0.5". */
const lineLegend = (line: number, market?: string) => ({ color: LINE_COLOR, label: market === 'anytime_td' ? 'Scored' : `Line ${line}`, line: true });

/** "Today" / "This week" (league copy) above the current rung's bar. */
function TodayTag({ x, y, width, index, today, label }: { x?: number | string; y?: number | string; width?: number | string; index?: number; today: boolean[]; label: string }) {
  if (index == null || !today[index] || !fin(x, y, width)) return null;
  return <text x={Number(x) + Number(width) / 2} y={Number(y) - 5} textAnchor="middle" data-testid="streak-ladder-today" style={{ ...AXIS, fill: 'var(--text)', fontWeight: 600 }}>{label}</text>;
}

export function LadderChart({ ladder, side = 'over', market }: { ladder: StreakLadderStep[]; side?: 'over' | 'under'; market?: string }) {
  const league = useStreakLeague();
  const rows = ladderRows(ladder, market, league.copy.ladderNow);
  const [sel, setSel] = useState<string | null>(null);
  const reduced = usePrefersReducedMotion();
  const anyPrice = rows.some((r) => r.priceOnly != null);
  const data = rows.map((r) => ({ ...r, pct: r.rate == null ? null : Math.round(r.rate * 100) }));
  return (
    <ChartFrame title={side === 'under' ? `Line ladder · hit rate Under X · this season, counted games` : 'Line ladder · this season, counted games'} testId="streak-ladder" readout={sel}
      legend={<Legend items={[{ color: 'var(--win)', label: '≥ 90%' }, { color: 'var(--warn)', label: '80–90%' }, { color: 'var(--text-3)', label: '< 80%' }, { color: LINE_COLOR, label: '90% bar', line: true }]} />}
      rows={rows.map((r) => ({ label: r.label, text: r.text }))}>
      {rows.length ? (
        <div>
          <div style={{ height: 190 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 18, right: 8, bottom: 0, left: -18 }} barCategoryGap="18%">
              <XAxis dataKey="label" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--surface-3)' }} interval={0} />
              <YAxis tick={AXIS} tickLine={false} axisLine={false} domain={[0, 100]} ticks={[0, 50, 90, 100]} unit="%" />
              <Tooltip content={<Tip onActive={setSel} />} cursor={{ fill: 'rgba(255,255,255,0.05)' }} isAnimationActive={false} />
              <ReferenceLine y={PASS_RATE * 100} stroke={LINE_COLOR} strokeDasharray="4 3" strokeOpacity={0.8} />
              <Bar dataKey="pct" maxBarSize={rows.length <= 3 ? 56 : undefined} isAnimationActive={!reduced} radius={[2, 2, 0, 0]} onClick={(_d, i) => setSel(rows[i].text)} cursor="pointer">
                {data.map((r) => (
                  <Cell key={r.key} fill={TONE_FILL[r.tone]} stroke={r.today ? 'var(--text)' : 'none'} strokeWidth={r.today ? 2 : 0} />
                ))}
                <LabelList dataKey="pct" content={<TodayTag today={data.map((r) => r.today)} label={league.copy.ladderNow} />} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          </div>
          {rows.length <= 3 && rows.some((r) => r.today) ? (
            // Few rungs: the caption sits on today's rung, not between them.
            <div className="mono" aria-hidden data-testid="streak-ladder-caption" style={{ display: 'flex', marginLeft: 26, marginRight: 8, fontSize: 10, color: 'var(--text-3)', letterSpacing: '0.06em', textTransform: 'uppercase' }}>
              {rows.map((r) => <span key={r.key} style={{ flex: 1, textAlign: 'center' }}>{r.today ? 'Line' : ''}</span>)}
            </div>
          ) : (
            <div className="mono" aria-hidden data-testid="streak-ladder-caption" style={{ marginLeft: 26, marginRight: 8, textAlign: 'center', fontSize: 10, color: 'var(--text-3)', letterSpacing: '0.06em', textTransform: 'uppercase' }}>Line</div>
          )}
          <div className="mono" aria-hidden style={{ display: 'flex', marginLeft: 26, marginRight: 8, fontSize: 10, color: 'var(--text-3)' }}>
            {rows.map((r) => (
              <span key={r.key} style={{ flex: 1, minWidth: 0, textAlign: 'center', lineHeight: 1.35, color: r.today ? 'var(--text)' : undefined }}>
                <span style={{ display: 'block', fontSize: 12, fontWeight: 600, color: 'var(--text)' }}>{r.rate == null ? '—' : fmtRate(r.rate)}</span>
                <span style={{ display: 'block' }}>{r.sample}</span>
                {anyPrice ? <span style={{ display: 'block' }}>{r.priceOnly ?? '—'}</span> : null}
                {anyPrice ? <span className="sb-lad-book" style={{ display: 'block' }}>{r.bookText ?? ''}</span> : null}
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
