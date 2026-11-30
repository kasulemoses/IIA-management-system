"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { Me } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { safeNext } from "@/lib/navigation";

export function VerifyForm() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [useRecovery, setUseRecovery] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = String(new FormData(event.currentTarget).get("code") ?? "");
    setPending(true);
    setError(null);
    try {
      const me = await apiFetch<Me>("/auth/mfa/verify", { method: "POST", json: { code } });
      if (me.recovery_codes_left <= 3) {
        router.push(`/staff/account?recovery_low=1`);
      } else {
        router.push(next);
      }
      router.refresh();
    } catch (err) {
      // A locked account ends the session: go back to the start.
      if (err instanceof ApiError && err.status === 401 && err.message === "Please sign in.") {
        router.push("/login");
        return;
      }
      setError(errorMessage(err));
      setPending(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      {error && <Alert tone="danger">{error}</Alert>}
      {useRecovery ? (
        <Field label="Recovery code" htmlFor="code" hint="One of the codes you saved, e.g. abcde-fghjk">
          <Input id="code" name="code" autoComplete="off" required autoFocus />
        </Field>
      ) : (
        <Field label="Verification code" htmlFor="code">
          <Input
            id="code"
            name="code"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9 ]{6,7}"
            maxLength={7}
            required
            autoFocus
            className="text-center font-mono text-lg tracking-[0.4em]"
          />
        </Field>
      )}
      <Button type="submit" className="w-full" disabled={pending}>
        {pending ? "Checking…" : "Verify"}
      </Button>
      <div className="flex justify-between text-sm">
        <button
          type="button"
          className="text-brand-700 hover:underline"
          onClick={() => {
            setUseRecovery(!useRecovery);
            setError(null);
          }}
        >
          {useRecovery ? "Use authenticator app" : "Use a recovery code"}
        </button>
        <Link href="/login" className="text-fg-muted hover:underline">
          Start again
        </Link>
      </div>
    </form>
  );
}
