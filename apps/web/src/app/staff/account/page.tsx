import type { Metadata } from "next";
import { Suspense } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { requireStaff } from "@/lib/auth/session";

import { ChangePasswordForm } from "./change-password-form";

import { PageSkeleton } from "../page-skeleton";

export const metadata: Metadata = { title: "My account" };

async function AccountPageContent(props: PageProps<"/staff/account">) {
  const me = await requireStaff();
  const sp = await props.searchParams;

  return (
    <>
      <PageHeader title="My account" description={me.user.email} />
      {sp.recovery_low && (
        <Alert tone="warning" className="mb-6" title="You signed in with a recovery code">
          You have {me.recovery_codes_left} recovery codes left. If you have lost your phone, ask an
          administrator to reset your two-step verification so you can set it up again.
        </Alert>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardTitle>Change password</CardTitle>
          <CardDescription>Your other devices will be signed out.</CardDescription>
          <ChangePasswordForm />
        </Card>
        <Card>
          <CardTitle>Two-step verification</CardTitle>
          <div className="mt-3 space-y-2 text-sm">
            <p className="flex items-center gap-2">
              Status: <Badge tone="success">On</Badge>
            </p>
            <p className="text-fg-muted">Recovery codes left: {me.recovery_codes_left} of 10</p>
            <p className="text-fg-muted">
              New phone? Ask an administrator to reset your two-step verification, then set it up
              again at your next sign-in.
            </p>
          </div>
        </Card>
        <Card>
          <CardTitle>Your roles</CardTitle>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {me.roles.length ? (
              me.roles.map((r) => (
                <Badge key={r.key} tone="brand">
                  {r.name}
                </Badge>
              ))
            ) : (
              <span className="text-sm text-fg-muted">No roles yet.</span>
            )}
          </div>
        </Card>
      </div>
    </>
  );
}

// Each page has its own boundary: on navigation between staff pages only the
// page re-renders, so a boundary in the shared layout would not cover it.
export default function AccountPage(props: PageProps<"/staff/account">) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <AccountPageContent {...props} />
    </Suspense>
  );
}
