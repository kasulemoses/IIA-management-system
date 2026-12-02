import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthCard } from "../auth-card";
import { SetPasswordForm } from "../set-password-form";

export const metadata: Metadata = { title: "Choose a new password" };

export default function ResetPasswordPage() {
  return (
    <AuthCard title="Choose a new password">
      <Suspense>
        <SetPasswordForm
          endpoint="/auth/password/reset"
          submitLabel="Save new password"
          successMessage="Your password has been changed. You can now sign in."
        />
      </Suspense>
    </AuthCard>
  );
}
