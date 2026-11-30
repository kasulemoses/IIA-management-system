import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthCard } from "../auth-card";
import { SetPasswordForm } from "../set-password-form";

export const metadata: Metadata = { title: "Accept invitation" };

export default function AcceptInvitePage() {
  return (
    <AuthCard
      title="Welcome to IIA Uganda"
      description="Choose a password for your staff account."
    >
      <Suspense>
        <SetPasswordForm
          endpoint="/auth/invitations/accept"
          submitLabel="Create my account"
          successMessage="Your account is ready. Sign in to set up two-step verification."
        />
      </Suspense>
    </AuthCard>
  );
}
