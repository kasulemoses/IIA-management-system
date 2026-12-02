import Link from "next/link";

import { cn } from "@/lib/cn";

/** The IIA Uganda mark and name. `tone="light"` is for dark backgrounds. */
export function BrandMark({
  href = "/",
  tone = "dark",
  subtitle = "Institute of Internal Auditors",
  className,
}: {
  href?: string;
  tone?: "dark" | "light";
  subtitle?: string | null;
  className?: string;
}) {
  return (
    <Link href={href} className={cn("flex items-center gap-3", className)}>
      <span
        aria-hidden
        className={cn(
          "grid size-9 shrink-0 place-items-center rounded-lg text-[13px] font-bold tracking-tight shadow-sm",
          tone === "dark" ? "bg-primary text-white" : "bg-white text-navy-900",
        )}
      >
        IIA
      </span>
      <span className="min-w-0 leading-tight">
        <span className={cn("block truncate text-sm font-semibold", tone === "dark" ? "text-fg" : "text-white")}>
          IIA Uganda
        </span>
        {subtitle && (
          <span className={cn("block truncate text-xs", tone === "dark" ? "text-fg-muted" : "text-navy-200")}>
            {subtitle}
          </span>
        )}
      </span>
    </Link>
  );
}
