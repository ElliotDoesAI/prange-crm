import { notFound } from "next/navigation";
import type { Metadata } from "next";
import { publicFunnelApi, type PublicFunnel } from "@/lib/funnels-public";
import { FunnelRuntime } from "@/components/funnels/runtime/funnel-runtime";

export const dynamic = "force-dynamic";

async function resolve(host: string, slug: string): Promise<PublicFunnel | null> {
  try {
    return await publicFunnelApi.resolve(host, slug);
  } catch {
    return null;
  }
}

type Params = { host: string; slug: string };

export async function generateMetadata({
  params,
}: {
  params: Promise<Params>;
}): Promise<Metadata> {
  const { host, slug } = await params;
  const f = await resolve(host, slug);
  if (!f) return { title: "Funnel" };
  return {
    title: f.seo?.title || f.name,
    description: f.seo?.description,
    robots: f.status === "published" ? undefined : { index: false },
  };
}

export default async function HostFunnelPage({
  params,
}: {
  params: Promise<Params>;
}) {
  const { host, slug } = await params;
  const funnel = await resolve(host, slug);
  if (!funnel) notFound();
  if (funnel.status !== "published") notFound();
  return <FunnelRuntime funnel={funnel} />;
}
