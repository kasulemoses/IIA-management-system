"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import { errorMessage } from "@/lib/errors";

import { AuthCard } from "../auth-card";
import { SetPasswordForm } from "../set-password-form";

function RequestLink() {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      await apiFetch("/auth/member-activation", {
        method: "POST",
        json: { email: new FormData(event.currentTarget).get("email") },
      });
      setSent(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  if (sent) {
    return (
      <Alert tone="success" title="Check your email">
        If that address is on our member records, an activation link is on its way. If nothing
        arrives within a few minutes, check your spam folder or contact the secretariat to update
        your email address.
      </Alert>
    );
  }
  return (
    <form onSubmit={onSubmit} className="space-y-4">
      {error && <Alert tone="danger">{error}</Alert>}
      <Field
        label="Email"
        htmlFor="email"
        hint="Use the email address the Institute has for you."
      >
        <Input id="email" name="email" type="email" autoComplete="email" required autoFocus />
      </Field>
      <Button type="submit" className="w-full" disabled={pending}>
        {pending ? "Sending…" : "Send activation link"}
      </Button>
    </form>
  );
}

export function ActivateFlow() {
  const hasToken = Boolean(useSearchParams().get("token"));
  return hasToken ? (
    <AuthCard title="Activate your account" description="Choose a password for the member portal.">
      <SetPasswordForm
        endpoint="/auth/invitations/accept"
        submitLabel="Activate my account"
        successMessage="Your member portal account is ready. Sign in with your email and new password."
      />
    </AuthCard>
  ) : (
    <AuthCard
      title="Activate your member account"
      description="Existing IIA Uganda members can get a portal login by email."
      footer={
        <Link href="/login" className="hover:underline">
          Already activated? Sign in
        </Link>
      }
    >
      <RequestLink />
    </AuthCard>
  );
}
