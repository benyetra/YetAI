'use client';

import { Suspense, useCallback, useMemo, useState } from 'react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { ChevronDown, ChevronRight } from 'lucide-react';
import GameProjectionsGrid, {
  type GameProjectionSlipPick,
  type GameProjectionsVariant,
} from '@/components/yetai/MlbGameProjectionsGrid';
import { gameProjectionRows } from '@/lib/gameProjectionsFromApi';
import {
  DEFAULT_GAME_FILTERS,
  GAME_EDGE_MARKETS,
  GAME_MIN_EDGE_OPTIONS,
  GAME_SORTS,
  applyGameFiltersToQuery,
  filterAndSortGames,
  hasActiveGameFilters,
  parseGameFilters,
  type GameEdgeMarket,
  type GameFilterState,
  type GameSort,
} from '@/lib/gameProjectionFilters';

/** Leagues whose cards carry spread / total picks with an expected value (pick_ev). */
const FILTERABLE: ReadonlySet<GameProjectionsVariant> = new Set(['nba', 'wnba', 'nfl', 'nhl']);

type Props = {
  variant: GameProjectionsVariant;
  data: Record<string, Array<Record<string, unknown>>> | null;
  loading: boolean;
  isPastDate: boolean;
  onAddToSlip?: (pick: GameProjectionSlipPick) => void;
};

export default function GameProjectionsSection(props: Props) {
  if (!FILTERABLE.has(props.variant)) return <SectionBody {...props} filters={null} onFilters={null} />;
  // useSearchParams needs its own Suspense boundary; until it resolves, show the unfiltered cards.
  return (
    <Suspense fallback={<SectionBody {...props} filters={DEFAULT_GAME_FILTERS} onFilters={null} />}>
      <FilteredSection {...props} />
    </Suspense>
  );
}

function FilteredSection(props: Props) {
  const sp = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const filters = useMemo(() => parseGameFilters(sp), [sp]);
  const onFilters = useCallback(
    (patch: Partial<GameFilterState>) => {
      const query = applyGameFiltersToQuery(sp.toString(), { ...filters, ...patch });
      router.replace(`${pathname}${query}`, { scroll: false });
    },
    [sp, filters, router, pathname],
  );
  return <SectionBody {...props} filters={filters} onFilters={onFilters} />;
}

function SectionBody({
  variant,
  data,
  loading,
  isPastDate,
  onAddToSlip,
  filters,
  onFilters,
}: Props & {
  filters: GameFilterState | null;
  onFilters: ((patch: Partial<GameFilterState>) => void) | null;
}) {
  const [expanded, setExpanded] = useState(true);
  const allRows = useMemo(() => gameProjectionRows(variant, data), [variant, data]);
  const rows = useMemo(() => (filters ? filterAndSortGames(allRows, filters) : allRows), [allRows, filters]);
  const filteredOut = !loading && allRows.length > 0 && rows.length === 0;

  return (
    <section style={{ marginBottom: 24 }}>
      <div style={{ marginBottom: expanded ? 12 : 0 }}>
        <button
          type="button"
          className="predictions-table-toggle"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
        >
          {expanded ? <ChevronDown size={18} /> : <ChevronRight size={18} />}
          <h2 className="type-section-title" style={{ margin: 0 }}>
            Game projections
          </h2>
        </button>
        <p className="dim" style={{ fontSize: 12, margin: '4px 0 0' }}>
          Win-probability and projected score by ML model
        </p>
      </div>
      {expanded && filters && (
        <GameFilterBar filters={filters} onFilters={onFilters} shown={rows.length} total={allRows.length} loading={loading} />
      )}
      {expanded &&
        (filteredOut ? (
          <section className="card" style={{ padding: 24, textAlign: 'center' }} data-testid="game-proj-filtered-empty">
            <p className="dim" style={{ marginBottom: 12 }}>No games have a pick with this much expected value.</p>
            {onFilters ? (
              <button type="button" className="btn btn-sm" onClick={() => onFilters({ minEdge: null })}>
                Clear EV filter
              </button>
            ) : null}
          </section>
        ) : (
          <GameProjectionsGrid
            rows={rows}
            loading={loading}
            isPastDate={isPastDate}
            variant={variant}
            onAddToSlip={onAddToSlip}
          />
        ))}
    </section>
  );
}

function GameFilterBar({
  filters,
  onFilters,
  shown,
  total,
  loading,
}: {
  filters: GameFilterState;
  onFilters: ((patch: Partial<GameFilterState>) => void) | null;
  shown: number;
  total: number;
  loading: boolean;
}) {
  const disabled = !onFilters;
  const set = (patch: Partial<GameFilterState>) => onFilters?.(patch);
  return (
    <div
      className="card"
      role="group"
      aria-label="Game projection filters"
      style={{ display: 'flex', flexWrap: 'wrap', gap: '10px 12px', alignItems: 'center', padding: '12px 14px', marginBottom: 12 }}
    >
      <select
        className="select"
        aria-label="Edge on"
        title="Which pick's expected value the filter and sort use"
        style={{ width: 'auto', flex: '1 1 160px', maxWidth: 240 }}
        disabled={disabled}
        value={filters.market}
        onChange={(e) => set({ market: e.target.value as GameEdgeMarket })}
      >
        {GAME_EDGE_MARKETS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
      </select>
      <select
        className="select"
        aria-label="Minimum expected value"
        title="Hide games without a pick whose expected value at the best price is at least this"
        style={{ width: 'auto', flex: '1 1 160px', maxWidth: 240 }}
        disabled={disabled}
        value={filters.minEdge == null ? '' : String(filters.minEdge)}
        onChange={(e) => set({ minEdge: e.target.value === '' ? null : Number(e.target.value) })}
      >
        <option value="">Min EV: Any</option>
        {GAME_MIN_EDGE_OPTIONS.map(([pts, label]) => <option key={pts} value={pts}>{label}</option>)}
      </select>
      <select
        className="select"
        aria-label="Sort games by"
        title="Edge puts games with a pick first, highest expected value first"
        style={{ width: 'auto', flex: '1 1 140px', maxWidth: 200 }}
        disabled={disabled}
        value={filters.sort}
        onChange={(e) => set({ sort: e.target.value as GameSort })}
      >
        {GAME_SORTS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
      </select>
      {hasActiveGameFilters(filters) && !loading ? (
        <span className="dim" style={{ fontSize: 12.5 }} data-testid="game-proj-count">
          {shown} of {total} games
        </span>
      ) : null}
    </div>
  );
}
