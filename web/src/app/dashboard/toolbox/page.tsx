"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
export default function ToolboxRedirect() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/dashboard/checkout-links");
  }, [router]);
  return null;
}
