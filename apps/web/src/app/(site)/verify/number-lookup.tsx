"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { Verification } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";

import { VerificationResult } from "./verification-result";

export function NumberLookup() {
  const [result, setResult] = useState<Verification | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const number = String(new FormData(event.currentTarget).get("number") ?? "").trim();
    setError(null);
    setResult(null);
    try {
      setResult(await apiFetch<Verification>(`/public/verify?number=${encodeURIComponent(number)}`));
    } catch (err) {
      setError(err instanceof ApiError && err.status === 404 ? "No member has this membership number." : errorMessage(err));
    }
  }

  return (
    <div className="space-y-4">
      <form onSubmit={onSubmit} className="flex items-end gap-2">
        <div className="flex-1">
          <Field label="Membership number" htmlFor="number">
            <Input id="number" name="number" required minLength={2} />
          </Field>
        </div>
        <Button type="submit">Check</Button>
      </form>
      {error && <Alert tone="warning">{error}</Alert>}
      {result && <VerificationResult v={result} />}
    </div>
  );
}
