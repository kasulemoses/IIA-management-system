"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { Me } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { destinationFor, goTo } from "@/lib/navigation";

export function LoginForm() {
  const params = useSearchParams();
  const requested = params.get("next");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setPending(true);
    setError(null);
    try {
      const me = await apiFetch<Me>("/auth/login", {
        method: "POST",
        json: { email: form.get("email"), password: form.get("password") },
      });
      const next = destinationFor(me.user.user_type, requested);
      const qs = `?next=${encodeURIComponent(next)}`;
      if (me.session_state === "mfa_required") goTo(`/login/verify${qs}`);
      else if (me.session_state === "mfa_setup_required") goTo(`/setup-2fa${qs}`);
      else goTo(next);
    } catch (err) {
      setError(errorMessage(err));
      setPending(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label="Email" htmlFor="email">
        <Input id="email" name="email" type="email" autoComplete="username" required autoFocus />
      </Field>
      <Field label="Password" htmlFor="password">
        <Input
          id="password"
          name="password"
          type="password"
          autoComplete="current-password"
          required
        />
      </Field>
      <Button type="submit" className="w-full" disabled={pending}>
        {pending ? "Signing in…" : "Sign in"}
      </Button>
      <p className="text-center text-sm">
        <Link href="/forgot-password" className="text-brand-700 hover:underline">
          Forgot your password?
        </Link>
      </p>
      <p className="border-t border-border pt-4 text-center text-sm text-fg-muted">
        IIA Uganda member signing in for the first time?{" "}
        <Link href="/activate" className="font-medium text-brand-700 hover:underline">
          Activate your account
        </Link>
      </p>
    </form>
  );
}
