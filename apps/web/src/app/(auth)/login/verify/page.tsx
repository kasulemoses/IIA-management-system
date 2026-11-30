import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthCard } from "../../auth-card";
import { VerifyForm } from "./verify-form";

export const metadata: Metadata = { title: "Two-step verification" };

export default function VerifyPage() {
  return (
    <AuthCard
      title="Two-step verification"
      description="Enter the 6-digit code from your authenticator app."
    >
      <Suspense>
        <VerifyForm />
      </Suspense>
    </AuthCard>
  );
}
