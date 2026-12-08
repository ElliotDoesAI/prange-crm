import { notFound } from "next/navigation";
import type { Metadata } from "next";
import { publicFunnelApi, type PublicFunnel } from "@/lib/funnels-public";
import { FunnelRuntime } from "@/components/funnels/runtime/funnel-runtime";

export const dynamic = "force-dynamic";

function firstString(value: string | string[] | undefined): string | undefined {
  if (typeof value === "string" && value) return value;
  if (Array.isArray(value) && typeof value[0] === "string" && value[0]) {
    return value[0];
  }
  return undefined;
}

async function load(
  funnelId: string,
  previewToken?: string
): Promise<PublicFunnel | null> {
  try {
    return await publicFunnelApi.get(funnelId, previewToken);
  } catch {
    return null;
  }
}

type Params = { funnelId: string };
type Search = { preview_token?: string | string[] };

export async function generateMetadata({
  params,
  searchParams,
}: {
  params: Promise<Params>;
  searchParams: Promise<Search>;
}): Promise<Metadata> {
  const { funnelId } = await params;
  const sp = await searchParams;
  const previewToken = firstString(sp?.preview_token);
  const f = await load(funnelId, previewToken);
  if (!f) return { title: "Funnel" };
  return {
    title: f.seo?.title || f.name,
    description: f.seo?.description,
    robots: f.status === "published" ? undefined : { index: false },
  };
}

export default async function PublicFunnelPage({
  params,
  searchParams,
}: {
  params: Promise<Params>;
  searchParams: Promise<Search>;
}) {
  const { funnelId } = await params;
  const sp = await searchParams;
  const previewToken = firstString(sp?.preview_token);
  const funnel = await load(funnelId, previewToken);
  if (!funnel) notFound();
  return (
    <>
      <p className="px-4 py-2 text-center text-sm">
        This page records step views and bookings with a session ID that links events from your visit.
      </p>
      <FunnelRuntime funnel={funnel} previewToken={previewToken} />
    </>
  );
}
