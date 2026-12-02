import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthCard } from "../auth-card";
import { MfaSetupFlow } from "./mfa-setup-flow";

export const metadata: Metadata = { title: "Set up two-step verification" };

export default function SetupMfaPage() {
  return (
    <AuthCard
      title="Set up two-step verification"
      description="Staff accounts are protected with a code from an authenticator app (Google Authenticator, Microsoft Authenticator, Authy…)."
    >
      <Suspense>
        <MfaSetupFlow />
      </Suspense>
    </AuthCard>
  );
}
