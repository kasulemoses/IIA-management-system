import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { MembershipCategory } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../page-skeleton";
import { ImportWizard } from "./import-wizard";

export const metadata: Metadata = { title: "Import members" };

async function ImportContent() {
  const me = await requireStaff();
  if (!can(me, "members.manage")) return <NoAccess />;
  const categories = await serverFetch<MembershipCategory[]>("/membership/categories");
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/staff/members" className="text-brand-700 hover:underline">
          ← Members
        </Link>
      </p>
      <PageHeader
        title="Import members"
        description="Bring in members from IIA Global, the ERP or a spreadsheet. You see a full check before anything is saved, and importing the same people again updates them instead of creating duplicates."
      />
      <ImportWizard categories={categories} />
    </>
  );
}

export default function ImportMembersPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ImportContent />
    </Suspense>
  );
}
