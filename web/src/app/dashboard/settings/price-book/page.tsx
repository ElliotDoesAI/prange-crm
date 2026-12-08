"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
export default function PriceBookSettingsRedirect() {
  const router = useRouter();
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const qs = params.toString();
    router.replace(`/dashboard/price-book${qs ? `?${qs}` : ""}`);
  }, [router]);
  return null;
}
