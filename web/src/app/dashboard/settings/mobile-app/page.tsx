"use client";
import Link from "next/link";
import { useMe } from "@/lib/use-me";
import { appName } from "@/lib/brand";
export default function MobileApp() {
  const { me } = useMe();
  return (
    <section>
      <h1>{appName} mobile app</h1>
      {me && <p>Workspace: {me.org_name}</p>}
      <p>Store links are examples for this reference app.</p>
      <p>
        <a href="https://example.com/ios">iOS store placeholder</a>
      </p>
      <p>
        <a href="https://example.com/android">Android store placeholder</a>
      </p>
      <Link href="/dashboard/settings/my-profile">Account settings</Link>
    </section>
  );
}
