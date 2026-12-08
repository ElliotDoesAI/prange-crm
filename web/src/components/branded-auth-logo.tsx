import { appName } from "@/lib/brand";
export function BrandedAuthLogo({ className }: { className?: string }) {
  return <span className={className}>{appName}</span>;
}
