"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Skeleton } from "@/components/ui/page-header";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { MfaSetup } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { goTo, safeNext } from "@/lib/navigation";

export function MfaSetupFlow() {
  const next = safeNext(useSearchParams().get("next"));
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [saved, setSaved] = useState(false);
  const requested = useRef(false);

  useEffect(() => {
    // Each call creates a new secret, so never request twice (React dev runs effects twice).
    if (requested.current) return;
    requested.current = true;
    apiFetch<MfaSetup>("/auth/mfa/setup", { method: "POST" })
      .then(setSetup)
      .catch((err: unknown) => {
        // Signed in but today's code not entered yet: go to the code step.
        if (err instanceof ApiError && err.status === 401 && err.message.startsWith("Enter your verification code"))
          goTo(`/login/verify?next=${encodeURIComponent(next)}`);
        // Not signed in: start again.
        else if (err instanceof ApiError && err.status === 401) goTo("/login");
        // Already set up, e.g. after a refresh or using the back button: carry on.
        else if (err instanceof ApiError && err.status === 422) goTo(next);
        else setError(errorMessage(err));
      });
  }, [next]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = String(new FormData(event.currentTarget).get("code") ?? "");
    setPending(true);
    setError(null);
    try {
      const result = await apiFetch<{ recovery_codes: string[] }>("/auth/mfa/enable", {
        method: "POST",
        json: { code },
      });
      setCodes(result.recovery_codes);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  if (codes) {
    return (
      <div className="space-y-4">
        <Alert tone="success" title="Two-step verification is on">
          Save these recovery codes somewhere safe. Each one works once if you lose your phone.
        </Alert>
        <ul className="grid grid-cols-2 gap-2 rounded-lg bg-surface-muted p-4 font-mono text-sm">
          {codes.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
        <div className="flex gap-2">
          <Button
            variant="secondary"
            className="flex-1"
            onClick={() => void navigator.clipboard.writeText(codes.join("\n"))}
          >
            Copy codes
          </Button>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} />
          I have saved my recovery codes
        </label>
        <Button
          className="w-full"
          disabled={!saved}
          onClick={() => goTo(next)}
        >
          Continue
        </Button>
      </div>
    );
  }

  if (!setup) return error ? <Alert tone="danger">{error}</Alert> : <Skeleton rows={4} />;

  return (
    <form onSubmit={onSubmit} className="space-y-5">
      <ol className="list-decimal space-y-1 pl-5 text-sm text-fg-muted">
        <li>Open your authenticator app and add an account.</li>
        <li>Scan this QR code, or type the key below.</li>
        <li>Enter the 6-digit code the app shows.</li>
      </ol>
      {/* eslint-disable-next-line @next/next/no-img-element -- inline SVG data URI */}
      <img
        src={setup.qr_svg_data_uri}
        alt="QR code for your authenticator app"
        className="mx-auto size-48 rounded-lg border border-border bg-white p-2"
      />
      <p className="break-all rounded-lg bg-surface-muted px-3 py-2 text-center font-mono text-xs">
        {setup.secret.match(/.{1,4}/g)?.join(" ")}
      </p>
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label="6-digit code" htmlFor="code">
        <Input
          id="code"
          name="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={7}
          required
          className="text-center font-mono text-lg tracking-[0.4em]"
        />
      </Field>
      <Button type="submit" className="w-full" disabled={pending}>
        {pending ? "Checking…" : "Turn on two-step verification"}
      </Button>
    </form>
  );
}
