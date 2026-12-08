"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function CalendarConnectRedirect() {
  const router = useRouter();
  useEffect(() => {

    const params = new URLSearchParams(window.location.search);
    params.set("tab", "connect");
    router.replace(`/dashboard/settings/calendars?${params.toString()}`);
  }, [router]);
  return null;
}
