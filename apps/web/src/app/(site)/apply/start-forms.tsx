"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { PublicCategory } from "@/lib/api/types";
import { saveApplicationToken } from "@/lib/applications";
import { errorMessage } from "@/lib/errors";
import { goTo } from "@/lib/navigation";

export function StartForm({ categories }: { categories: PublicCategory[] }) {
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    setPending(true);
    setError(null);
    try {
      const result = await apiFetch<{ token: string | null; message: string }>("/public/applications", {
        method: "POST",
        json: {
          category_id: f.get("category_id"),
          first_name: f.get("first_name"),
          last_name: f.get("last_name"),
          email: f.get("email"),
          phone: f.get("phone") || null,
        },
      });
      if (result.token) {
        saveApplicationToken(result.token);
        goTo("/apply/form");
        return;
      }
      setMessage(result.message);
    } catch (err) {
      setError(errorMessage(err));
    }
    setPending(false);
  }

  if (message) return <Alert tone="info">{message}</Alert>;
  return (
    <form onSubmit={onSubmit} className="space-y-4">
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label="Membership category" htmlFor="category_id">
        <Select id="category_id" name="category_id" required defaultValue={categories[0]?.id}>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="First name" htmlFor="first_name">
          <Input id="first_name" name="first_name" required autoComplete="given-name" />
        </Field>
        <Field label="Last name / surname" htmlFor="last_name">
          <Input id="last_name" name="last_name" required autoComplete="family-name" />
        </Field>
      </div>
      <Field label="Email" htmlFor="email" hint="We send your application link and decision here.">
        <Input id="email" name="email" type="email" required autoComplete="email" />
      </Field>
      <Field label="Phone" htmlFor="phone">
        <Input id="phone" name="phone" type="tel" autoComplete="tel" />
      </Field>
      <Button type="submit" className="w-full" disabled={pending || categories.length === 0}>
        {pending ? "Starting…" : "Start application"}
      </Button>
    </form>
  );
}

export function ResumeForm() {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await apiFetch("/public/applications/resume", {
        method: "POST",
        json: { email: new FormData(event.currentTarget).get("email") },
      });
      setSent(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  if (sent) {
    return <Alert tone="success">If you have an application in progress, a link is on its way to your email.</Alert>;
  }
  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="flex-1">
        <Field label="Email" htmlFor="resume-email">
          <Input id="resume-email" name="email" type="email" required autoComplete="email" />
        </Field>
      </div>
      <Button type="submit" variant="secondary">
        Email my link
      </Button>
    </form>
  );
}
