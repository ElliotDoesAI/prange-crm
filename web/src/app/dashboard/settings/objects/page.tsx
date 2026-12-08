"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
export default function CustomObjectsSettingsRedirect() {
  const router = useRouter();
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    params.set("tab", "objects");
    router.replace(`/dashboard/settings/data?${params.toString()}`);
  }, [router]);
  return null;
}
