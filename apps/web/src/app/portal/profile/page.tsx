import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { PortalProfile, ProfileChange } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";

import { PageSkeleton } from "../../staff/page-skeleton";
import { SignOutButton } from "../../staff/sign-out-button";
import { LeaveMembership } from "./leave-membership";
import { ProfileEditor } from "./profile-editor";

export const metadata: Metadata = { title: "My profile" };

async function ProfileContent() {
  await requireMember();
  const [profile, history] = await Promise.all([
    serverFetch<PortalProfile>("/portal/profile"),
    serverFetch<ProfileChange[]>("/portal/profile/changes"),
  ]);
  return (
    <>
      <PageHeader
        title="My profile"
        description="Keep your contact details up to date. Changes to your name, email or ID are checked by the secretariat first."
      />
      <ProfileEditor profile={profile} history={history.filter((h) => h.status !== "pending")} />
      <div className="mt-6 max-w-xl">
        <LeaveMembership lifecycle={profile.lifecycle} />
      </div>
      <div className="mt-8 md:hidden">
        <SignOutButton />
      </div>
    </>
  );
}

export default function ProfilePage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ProfileContent />
    </Suspense>
  );
}
