'use client';

import { Suspense, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { useAuth } from '@/components/Auth';
import PageHeader from '@/components/yetai/PageHeader';
import { LeagueChip } from '@/components/yetai/primitives';
import StreakBoard from '@/components/streaks/StreakBoard';
import { buildLoginUrl } from '@/lib/auth-redirect';
import { NFL_STREAK_LEAGUE } from '@/lib/streakLeague';

export default function NflStreaksPage() {
  const { isAuthenticated, loading: authLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!authLoading && !isAuthenticated) router.push(buildLoginUrl());
  }, [authLoading, isAuthenticated, router]);

  if (!isAuthenticated) return null;

  return (
    <Layout requiresAuth fullWidth>
      <PageHeader
        title="🏈 Streak Finder"
        subtitle={NFL_STREAK_LEAGUE.copy.subtitle}
        actions={<LeagueChip league="NFL" />}
      />
      <Suspense fallback={null}>
        <StreakBoard league={NFL_STREAK_LEAGUE} onUpgrade={() => router.push('/upgrade')} />
      </Suspense>
    </Layout>
  );
}
