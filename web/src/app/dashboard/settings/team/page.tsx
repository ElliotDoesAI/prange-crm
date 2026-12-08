"use client";
import * as React from "react";
import { useRouter } from "next/navigation";
export default function TeamRedirectPage() {
  const router = useRouter();
  React.useEffect(() => {
    router.replace("/dashboard/settings/staff");
  }, [router]);
  return (
    <div className="flex h-40 items-center justify-center text-sm text-muted-foreground">
      Redirecting to My Staff…
    </div>
  );
}
