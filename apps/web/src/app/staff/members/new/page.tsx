import type { Metadata } from "next";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { MembershipCategory, OrganisationRecord, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../page-skeleton";
import { MemberForm } from "../member-form";

export const metadata: Metadata = { title: "Add member" };

async function NewMemberContent() {
  const me = await requireStaff();
  if (!can(me, "members.manage")) return <NoAccess />;
  const [categories, orgs] = await Promise.all([
    serverFetch<MembershipCategory[]>("/membership/categories"),
    serverFetch<Page<OrganisationRecord>>("/organisations?page_size=100"),
  ]);
  return (
    <>
      <PageHeader title="Add member" description="For members joining through the application form, use Applications (coming in a later phase)." />
      <MemberForm categories={categories.filter((c) => c.is_active)} organisations={orgs.items} />
    </>
  );
}

export default function NewMemberPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <NewMemberContent />
    </Suspense>
  );
}
