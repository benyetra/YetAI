'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { useAuth } from '@/components/Auth';
import PageHeader from '@/components/yetai/PageHeader';
import ArbBoard, { ArbUnavailable } from '@/components/arbitrage/ArbBoard';
import { buildLoginUrl } from '@/lib/auth-redirect';
import { arbitrageEnabled } from '@/lib/arbitrage';

export default function ArbitragePage() {
  const { isAuthenticated, loading: authLoading, user } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!authLoading && !isAuthenticated) router.push(buildLoginUrl());
  }, [authLoading, isAuthenticated, router]);

  if (!isAuthenticated) return null;

  return (
    <Layout requiresAuth fullWidth>
      <PageHeader title="Arbitrage" subtitle="Guaranteed-return price gaps across books." />
      {arbitrageEnabled() && user?.is_admin ? <ArbBoard /> : <ArbUnavailable />}
    </Layout>
  );
}
