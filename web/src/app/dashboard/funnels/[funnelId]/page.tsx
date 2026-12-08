"use client";

import * as React from "react";
import { useParams, useRouter } from "next/navigation";
import { usePageData } from "@/lib/use-page-data";
import { ContentState } from "@/components/ui/content-state";
import { useMe } from "@/lib/use-me";
import { funnelsApi, type FunnelDetail } from "@/lib/funnels";
import { BuilderShell } from "@/components/funnels/builder/builder-shell";

export default function FunnelBuilderPage() {
  const params = useParams<{ funnelId: string }>();
  const router = useRouter();
  const { me, loading: meLoading } = useMe();
  const funnelId = params.funnelId;

  React.useEffect(() => {
    if (!meLoading && me?.is_client) router.replace("/dashboard/funnels");
  }, [meLoading, me?.is_client, router]);

  const state = usePageData<FunnelDetail>({
    cacheKey: `funnels/builder/detail#${funnelId}`,
    fetcher: () => funnelsApi.detail(funnelId),
  });

  if (me?.is_client) return null;

  return (
    <ContentState state={state} variant="plain">
      {(detail) => <BuilderShell initial={detail} />}
    </ContentState>
  );
}
