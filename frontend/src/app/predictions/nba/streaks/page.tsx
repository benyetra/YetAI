'use client';

import { Suspense, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { useAuth } from '@/components/Auth';
import PageHeader from '@/components/yetai/PageHeader';
import { LeagueChip } from '@/components/yetai/primitives';
import StreakBoard from '@/components/streaks/StreakBoard';
import { buildLoginUrl } from '@/lib/auth-redirect';

export default function NbaStreaksPage() {
  const { isAuthenticated, loading: authLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!authLoading && !isAuthenticated) router.push(buildLoginUrl());
  }, [authLoading, isAuthenticated, router]);

  if (!isAuthenticated) return null;

  return (
    <Layout requiresAuth fullWidth>
      <PageHeader
        title="🏀 Streak Finder"
        subtitle="A rules-based filter: five hit-rate checks against today's line. It surfaces props with a long record, not a guaranteed edge."
        actions={<LeagueChip league="NBA" />}
      />
      <Suspense fallback={null}>
        <StreakBoard onUpgrade={() => router.push('/upgrade')} />
      </Suspense>
    </Layout>
  );
}
