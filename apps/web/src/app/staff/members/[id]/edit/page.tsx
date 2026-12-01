import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { NoAccess, PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { Member, MembershipCategory, OrganisationRecord, Page } from "@/lib/api/types";
import { can, requireStaff } from "@/lib/auth/session";

import { PageSkeleton } from "../../../page-skeleton";
import { MemberForm } from "../../member-form";

export const metadata: Metadata = { title: "Edit member" };

async function EditMemberContent(props: PageProps<"/staff/members/[id]/edit">) {
  const me = await requireStaff();
  if (!can(me, "members.manage")) return <NoAccess />;
  const { id } = await props.params;
  const [member, categories, orgs] = await Promise.all([
    serverFetch<Member>(`/members/${id}`),
    serverFetch<MembershipCategory[]>("/membership/categories"),
    serverFetch<Page<OrganisationRecord>>("/organisations?page_size=100"),
  ]);
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href={`/staff/members/${member.id}`} className="text-brand-700 hover:underline">
          ← {member.full_name}
        </Link>
      </p>
      <PageHeader title={`Edit ${member.full_name}`} description="Changes are recorded in the activity log." />
      <MemberForm member={member} categories={categories} organisations={orgs.items} />
    </>
  );
}

export default function EditMemberPage(props: PageProps<"/staff/members/[id]/edit">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <EditMemberContent {...props} />
    </Suspense>
  );
}
