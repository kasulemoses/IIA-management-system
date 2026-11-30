import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthCard } from "../auth-card";
import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <AuthCard title="Sign in" description="Staff access to the IIA Uganda management system.">
      <Suspense>
        <LoginForm />
      </Suspense>
    </AuthCard>
  );
}
