import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { Organisation } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../page-skeleton";
import { SettingsForm } from "./settings-form";

export const metadata: Metadata = { title: "Settings" };

async function SettingsContent() {
  const me = await requireStaff();
  if (!can(me, "settings.manage")) return <NoAccess />;
  const org = await serverFetch<Organisation>("/settings/organisation");
  return (
    <>
      <PageHeader title="Settings" description="Shown on invoices, receipts and emails. Changes are recorded in the activity log." />
      <SettingsForm org={org} />
    </>
  );
}

export default function SettingsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <SettingsContent />
    </Suspense>
  );
}
