import type { Metadata } from "next";
import Link from "next/link";
import { ArrowRight, FileBarChart } from "lucide-react";
import { Suspense } from "react";

import { Card } from "@/components/ui/card";
import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../page-skeleton";
import { REPORTS } from "./catalog";

export const metadata: Metadata = { title: "Reports" };

async function ReportsContent() {
  const me = await requireStaff();
  if (!can(me, "reports.read")) return <NoAccess />;
  const available = REPORTS.filter((r) => !r.permission || can(me, r.permission));
  return (
    <>
      <PageHeader
        title="Reports"
        description="View on screen, or download as Excel or PDF. Downloads are recorded in the activity log."
      />
      <div className="grid gap-4 md:grid-cols-2">
        {available.map((r) => (
          <Link key={r.key} href={`/staff/reports/${r.key}`} className="group">
            <Card className="h-full transition-colors group-hover:border-brand-300">
              <div className="flex items-start gap-3">
                <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-700 ring-1 ring-brand-100">
                  <FileBarChart className="size-[18px]" aria-hidden />
                </span>
                <div className="min-w-0">
                  <h2 className="font-semibold text-brand-950">{r.title}</h2>
                  <p className="mt-1 text-sm text-fg-muted">{r.description}</p>
                  <span className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-brand-700">
                    Open
                    <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden />
                  </span>
                </div>
              </div>
            </Card>
          </Link>
        ))}
      </div>
    </>
  );
}

export default function ReportsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ReportsContent />
    </Suspense>
  );
}
