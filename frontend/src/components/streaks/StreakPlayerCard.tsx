'use client';

import type { StreakPick } from '@/lib/api/streaks';

export interface StreakPlayerCardProps {
  pickId: number | null;
  initialPick?: StreakPick | null;
  onClose: () => void;
  showGamble?: boolean;
}

/** Stub: the card body lands in t3. */
export default function StreakPlayerCard(props: StreakPlayerCardProps) {
  return props.pickId == null ? null : null;
}
