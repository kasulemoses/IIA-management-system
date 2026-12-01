"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { ApplicantView, ApplicationDetails, DocumentKind, PublicCategory } from "@/lib/api/types";
import { applicantFetch, applicationToken, openApplicantFile, uploadDocument } from "@/lib/applications";
import { cn } from "@/lib/cn";
import { errorMessage } from "@/lib/errors";
import { formatDate } from "@/lib/format";
import { formatMoney } from "@/lib/money";

const STEPS = ["About you", "Work & education", "Referee", "Documents", "Review & submit"] as const;

const DOCS: { kind: DocumentKind; label: string; hint: string; accept: string; required: boolean }[] = [
  { kind: "photo", label: "Passport-size photo", hint: "JPG or PNG, plain background.", accept: "image/jpeg,image/png", required: true },
  { kind: "certificate", label: "Highest academic certificate", hint: "PDF, or a clear JPG/PNG photo.", accept: ".pdf,image/jpeg,image/png", required: true },
  { kind: "reference", label: "Reference letter", hint: "From your supervisor or an IIA Uganda member.", accept: ".pdf,image/jpeg,image/png", required: true },
  { kind: "cv", label: "CV (optional)", hint: "PDF.", accept: ".pdf,image/jpeg,image/png", required: false },
  { kind: "other", label: "Other certificates (optional)", hint: "For example CIA, ACCA or CPA.", accept: ".pdf,image/jpeg,image/png", required: false },
];

function val(v: unknown): string {
  return v === null || v === undefined ? "" : String(v);
}

function text(f: FormData, name: string): string | null {
  const v = String(f.get(name) ?? "").trim();
  return v || null;
}

function num(f: FormData, name: string): number | null {
  const v = text(f, name);
  return v === null ? null : Number(v);
}

function TextField({
  name,
  label,
  value,
  type = "text",
  hint,
  required,
}: {
  name: string;
  label: string;
  value: unknown;
  type?: string;
  hint?: ReactNode;
  required?: boolean;
}) {
  return (
    <Field label={required ? label : `${label} (optional)`} htmlFor={name} hint={hint}>
      <Input id={name} name={name} type={type} defaultValue={val(value)} />
    </Field>
  );
}

function StatusView({ app }: { app: ApplicantView }) {
  const [error, setError] = useState<string | null>(null);
  const messages: Record<string, { tone: "info" | "success" | "warning" | "danger"; title: string; body: ReactNode }> = {
    submitted: {
      tone: "info",
      title: "Submitted: we are reviewing your application",
      body: "We aim to decide within 7 days of your first submission and will email you.",
    },
    approved: {
      tone: "success",
      title: "Approved: welcome to IIA Uganda",
      body: (
        <>
          Check your email for your subscription invoice and a link to activate your{" "}
          <Link href="/portal" className="underline">
            member portal
          </Link>{" "}
          account.
        </>
      ),
    },
    rejected: { tone: "danger", title: "Not approved", body: app.decision_note },
    withdrawn: { tone: "warning", title: "Withdrawn", body: "You withdrew this application." },
  };
  const m = messages[app.status];
  return (
    <div className="space-y-6">
      {m && (
        <Alert tone={m.tone} title={m.title}>
          {m.body}
        </Alert>
      )}
      {error && <Alert tone="danger">{error}</Alert>}
      {app.invoice && (
        <Card>
          <CardTitle>Application fee</CardTitle>
          <p className="mt-2 text-sm">
            Invoice <span className="font-mono">{app.invoice.number}</span>:{" "}
            {formatMoney(app.invoice.total, app.invoice.currency)} ·{" "}
            {app.invoice.status === "paid" ? (
              <Badge tone="success">Paid</Badge>
            ) : (
              <span className="font-medium">{formatMoney(app.invoice.balance, app.invoice.currency)} to pay</span>
            )}
          </p>
          {app.invoice.status !== "paid" && app.payment_instructions && (
            <div className="mt-3 rounded-lg bg-surface-muted px-3 py-2 text-sm whitespace-pre-line">
              <p className="mb-1 text-xs font-medium text-fg-muted">How to pay (quote the invoice number)</p>
              {app.payment_instructions}
            </div>
          )}
          <Button
            variant="secondary"
            size="sm"
            className="mt-4"
            onClick={() => openApplicantFile("/invoice.pdf").catch((e: unknown) => setError(errorMessage(e)))}
          >
            Download invoice (PDF)
          </Button>
        </Card>
      )}
      <Card>
        <CardTitle>Your details</CardTitle>
        <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
          {[
            ["Name", `${app.first_name} ${app.last_name}`],
            ["Email", app.email],
            ["Category", app.category_name],
            ["Employer", app.details.employer_name],
            ["Submitted", app.submitted_at ? formatDate(app.submitted_at) : "—"],
            ["Documents", `${app.documents.length} uploaded`],
          ].map(([k, v]) => (
            <div key={k}>
              <dt className="text-xs text-fg-muted">{k}</dt>
              <dd>{v || "—"}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </div>
  );
}

export function ApplicationWizard() {
  const [app, setApp] = useState<ApplicantView | null>(null);
  const [categories, setCategories] = useState<PublicCategory[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [step, setStep] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [missingOnSubmit, setMissingOnSubmit] = useState<string[]>([]);
  const [pending, setPending] = useState(false);
  const [saved, setSaved] = useState(false);

  function goToStep(next: number) {
    setStep(next);
    setError(null);
    setMissingOnSubmit([]);
    setSaved(false);
    window.scrollTo(0, 0);
  }

  const load = useCallback(async () => {
    if (!applicationToken()) {
      setLoadError("missing");
      return;
    }
    try {
      const [view, cats] = await Promise.all([
        applicantFetch<ApplicantView>(""),
        apiFetch<PublicCategory[]>("/public/membership-categories"),
      ]);
      setApp(view);
      setCategories(cats);
    } catch (err) {
      setLoadError(err instanceof ApiError && err.status === 404 ? "missing" : errorMessage(err));
    }
  }, []);

  useEffect(() => {
    const t = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(t);
  }, [load]);

  if (loadError === "missing") {
    return (
      <Alert tone="warning" title="We couldn't find your application in this browser">
        Open it from the link in your email, or{" "}
        <Link href="/apply" className="underline">
          ask for a new link
        </Link>
        .
      </Alert>
    );
  }
  if (loadError) return <Alert tone="danger">{loadError}</Alert>;
  if (!app) return <p className="text-fg-muted">Loading your application…</p>;

  const current = app;

  async function save(payload: Record<string, unknown>, next?: number) {
    setPending(true);
    setError(null);
    setSaved(false);
    try {
      const view = await applicantFetch<ApplicantView>("", { method: "PATCH", json: payload });
      setApp(view);
      if (next !== undefined) goToStep(next);
      setSaved(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  function details(f: FormData, keys: (keyof ApplicationDetails)[], numbers: (keyof ApplicationDetails)[] = []) {
    const out: Record<string, unknown> = {};
    for (const k of keys) out[k] = numbers.includes(k) ? num(f, k) : text(f, k);
    return out;
  }

  async function onAboutYou(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    await save(
      {
        category_id: f.get("category_id"),
        first_name: text(f, "first_name"),
        last_name: text(f, "last_name"),
        phone: text(f, "phone"),
        details: {
          ...details(f, ["title", "other_names", "gender", "date_of_birth", "nationality", "national_id", "alt_phone", "address", "district", "previous_member_id"]),
          previous_member: f.get("previous_member") === "on",
        },
      },
      1,
    );
  }

  async function onWork(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    await save(
      {
        details: details(
          f,
          ["employer_name", "job_title", "sector", "years_experience", "highest_qualification", "institution", "year_completed", "professional_qualifications"],
          ["years_experience", "year_completed"],
        ),
      },
      2,
    );
  }

  async function onReferee(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    await save(
      {
        details: details(f, ["referee_name", "referee_relationship", "referee_organisation", "referee_email", "referee_phone", "referee_member_id"]),
      },
      3,
    );
  }

  async function onUpload(kind: DocumentKind, file: File | undefined) {
    if (!file) return;
    setPending(true);
    setError(null);
    try {
      setApp(await uploadDocument(kind, file));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  async function onRemove(id: string) {
    setPending(true);
    setError(null);
    try {
      setApp(await applicantFetch<ApplicantView>(`/documents/${id}`, { method: "DELETE" }));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const declarations = Object.keys(current.declaration_texts).filter((k) => f.get(`decl-${k}`) === "on");
    setPending(true);
    setError(null);
    setMissingOnSubmit([]);
    try {
      await applicantFetch<ApplicantView>("", { method: "PATCH", json: { declarations } });
      setApp(await applicantFetch<ApplicantView>("/submit", { method: "POST" }));
      window.scrollTo(0, 0);
    } catch (err) {
      setError(errorMessage(err));
      if (err instanceof ApiError) {
        const d = err.details as { missing?: string[] } | null;
        setMissingOnSubmit(d?.missing ?? []);
      }
      setApp(await applicantFetch<ApplicantView>("").catch(() => current));
    } finally {
      setPending(false);
    }
  }

  const header = (
    <div className="mb-6">
      <p className="text-sm text-fg-muted">Application {app.reference}</p>
      <h1 className="text-2xl font-semibold tracking-tight">
        {app.editable ? "Your membership application" : `Application ${app.status}`}
      </h1>
    </div>
  );

  if (!app.editable) {
    return (
      <>
        {header}
        <StatusView app={app} />
      </>
    );
  }

  const d = app.details;
  const actions = (back: boolean, label = "Save and continue") => (
    <div className="flex flex-wrap items-center gap-3 pt-2">
      {back && (
        <Button variant="ghost" onClick={() => goToStep(step - 1)} disabled={pending}>
          Back
        </Button>
      )}
      <Button type="submit" disabled={pending}>
        {pending ? "Saving…" : label}
      </Button>
      {saved && <span className="text-sm text-success-700">Saved</span>}
    </div>
  );

  return (
    <>
      {header}
      {app.return_message && (
        <Alert tone="warning" title="Please update your application" className="mb-6">
          <p className="whitespace-pre-line">{app.return_message}</p>
          <p className="mt-2">Make the changes, then submit it again on the last step.</p>
        </Alert>
      )}
      <div className="grid gap-6 md:grid-cols-4">
        <nav aria-label="Application steps" className="md:col-span-1">
          <ol className="flex gap-2 overflow-x-auto md:flex-col">
            {STEPS.map((label, i) => (
              <li key={label}>
                <button
                  type="button"
                  onClick={() => goToStep(i)}
                  aria-current={i === step ? "step" : undefined}
                  className={cn(
                    "w-full whitespace-nowrap rounded-lg px-3 py-2 text-left text-sm font-medium",
                    i === step ? "bg-brand-800 text-white" : "text-fg-muted hover:bg-brand-50 hover:text-fg",
                  )}
                >
                  {i + 1}. {label}
                </button>
              </li>
            ))}
          </ol>
          <p className="mt-4 hidden text-xs text-fg-muted md:block">
            Your answers are saved on each step. Come back any time with the link in your email.
          </p>
        </nav>

        <div className="md:col-span-3">
          {error && (
            <Alert tone="danger" className="mb-4">
              {error}
              {missingOnSubmit.length > 0 && (
                <ul className="mt-2 list-disc pl-5">
                  {missingOnSubmit.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              )}
            </Alert>
          )}

          {step === 0 && (
            <Card>
              <CardTitle>About you</CardTitle>
              <form onSubmit={onAboutYou} className="mt-4 space-y-4">
                <Field label="Membership category" htmlFor="category_id">
                  <Select id="category_id" name="category_id" defaultValue={app.category_id}>
                    {categories.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </Select>
                </Field>
                <div className="grid gap-4 sm:grid-cols-4">
                  <TextField name="title" label="Title" value={d.title} hint="Mr, Ms, Dr…" />
                  <div className="sm:col-span-3 grid gap-4 sm:grid-cols-3">
                    <Field label="First name" htmlFor="first_name">
                      <Input id="first_name" name="first_name" defaultValue={app.first_name} required />
                    </Field>
                    <TextField name="other_names" label="Other names" value={d.other_names} />
                    <Field label="Last name" htmlFor="last_name">
                      <Input id="last_name" name="last_name" defaultValue={app.last_name} required />
                    </Field>
                  </div>
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  <TextField name="gender" label="Gender" value={d.gender} />
                  <TextField name="date_of_birth" label="Date of birth" value={d.date_of_birth} type="date" required />
                  <TextField name="nationality" label="Nationality" value={d.nationality ?? "Ugandan"} required />
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  <TextField name="national_id" label="National ID / passport no." value={d.national_id} required />
                  <Field label="Phone" htmlFor="phone">
                    <Input id="phone" name="phone" type="tel" defaultValue={app.phone ?? ""} required />
                  </Field>
                  <TextField name="alt_phone" label="Other phone" value={d.alt_phone} type="tel" />
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  <div className="sm:col-span-2">
                    <Field label="Postal / physical address" htmlFor="address">
                      <Textarea id="address" name="address" defaultValue={val(d.address)} />
                    </Field>
                  </div>
                  <TextField name="district" label="District / city" value={d.district} />
                </div>
                <fieldset className="rounded-lg border border-border p-4">
                  <legend className="px-1 text-sm font-medium">Were you an IIA member before?</legend>
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" name="previous_member" defaultChecked={Boolean(d.previous_member)} className="size-4" />
                    Yes, I was an IIA member (Uganda or elsewhere)
                  </label>
                  <div className="mt-3 max-w-xs">
                    <TextField
                      name="previous_member_id"
                      label="Old member ID"
                      value={d.previous_member_id}
                      hint="Forgot it? Leave it empty; we will look it up."
                    />
                  </div>
                </fieldset>
                {actions(false)}
              </form>
            </Card>
          )}

          {step === 1 && (
            <Card>
              <CardTitle>Work & education</CardTitle>
              <form onSubmit={onWork} className="mt-4 space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <TextField name="employer_name" label="Employer" value={d.employer_name} required />
                  <TextField name="job_title" label="Job title" value={d.job_title} required />
                  <TextField name="sector" label="Sector" value={d.sector} hint="Banking, Government, NGO…" />
                  <Field
                    label="Years of audit, risk or control experience"
                    htmlFor="years_experience"
                    hint="Full membership needs at least 1 year."
                  >
                    <Input id="years_experience" name="years_experience" type="number" min={0} max={60} defaultValue={val(d.years_experience)} />
                  </Field>
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  <TextField name="highest_qualification" label="Highest qualification" value={d.highest_qualification} required hint="e.g. BCom (Accounting)" />
                  <TextField name="institution" label="Institution" value={d.institution} required />
                  <TextField name="year_completed" label="Year completed" value={d.year_completed} type="number" />
                </div>
                <Field label="Professional qualifications (optional)" htmlFor="professional_qualifications" hint="e.g. CIA, ACCA, CPA(U), CISA, or studying for them.">
                  <Textarea id="professional_qualifications" name="professional_qualifications" defaultValue={val(d.professional_qualifications)} />
                </Field>
                {actions(true)}
              </form>
            </Card>
          )}

          {step === 2 && (
            <Card>
              <CardTitle>Referee</CardTitle>
              <CardDescription>Your supervisor, or a current IIA Uganda member who knows your work.</CardDescription>
              <form onSubmit={onReferee} className="mt-4 space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <TextField name="referee_name" label="Referee's full name" value={d.referee_name} required />
                  <Field label="How they know you" htmlFor="referee_relationship">
                    <Select id="referee_relationship" name="referee_relationship" defaultValue={val(d.referee_relationship)}>
                      <option value="">Choose…</option>
                      <option value="supervisor">My supervisor</option>
                      <option value="iia_member">An IIA Uganda member</option>
                    </Select>
                  </Field>
                  <TextField name="referee_organisation" label="Their organisation" value={d.referee_organisation} />
                  <TextField name="referee_member_id" label="Their IIA member ID" value={d.referee_member_id} hint="If they are an IIA member." />
                  <TextField name="referee_email" label="Their email" value={d.referee_email} type="email" required hint="Give their email, phone or both." />
                  <TextField name="referee_phone" label="Their phone" value={d.referee_phone} type="tel" required />
                </div>
                {actions(true)}
              </form>
            </Card>
          )}

          {step === 3 && (
            <Card>
              <CardTitle>Documents</CardTitle>
              <CardDescription>Up to 5 MB each. Uploading again replaces the earlier file.</CardDescription>
              <ul className="mt-4 divide-y divide-border">
                {DOCS.map((doc) => {
                  const uploaded = app.documents.filter((x) => x.kind === doc.kind);
                  return (
                    <li key={doc.kind} className="py-4">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <p className="font-medium">
                            {doc.label} {doc.required && uploaded.length === 0 && <Badge tone="warning">Needed</Badge>}
                            {uploaded.length > 0 && <Badge tone="success">Uploaded</Badge>}
                          </p>
                          <p className="text-xs text-fg-muted">{doc.hint}</p>
                        </div>
                        <label className={cn(buttonClasses("secondary", "sm"), "cursor-pointer", pending && "pointer-events-none opacity-50")}>
                          {uploaded.length > 0 && doc.kind !== "other" ? "Replace" : "Upload"}
                          <input
                            type="file"
                            accept={doc.accept}
                            className="sr-only"
                            onChange={(e) => {
                              void onUpload(doc.kind, e.target.files?.[0]);
                              e.target.value = "";
                            }}
                          />
                        </label>
                      </div>
                      {uploaded.map((u) => (
                        <div key={u.id} className="mt-2 flex flex-wrap items-center gap-3 text-sm">
                          <button
                            type="button"
                            className="text-brand-700 hover:underline"
                            onClick={() => openApplicantFile(`/documents/${u.id}`).catch((e: unknown) => setError(errorMessage(e)))}
                          >
                            {u.filename}
                          </button>
                          <span className="text-xs text-fg-muted">{Math.ceil(u.size / 1024)} KB</span>
                          <button type="button" className="text-xs text-danger-700 hover:underline" onClick={() => void onRemove(u.id)}>
                            Remove
                          </button>
                        </div>
                      ))}
                    </li>
                  );
                })}
              </ul>
              <div className="flex gap-3 pt-2">
                <Button variant="ghost" onClick={() => goToStep(2)}>
                  Back
                </Button>
                <Button onClick={() => goToStep(4)}>Continue</Button>
              </div>
            </Card>
          )}

          {step === 4 && (
            <Card>
              <CardTitle>Review & submit</CardTitle>
              {app.warnings.map((w) => (
                <Alert key={w} tone="warning" className="mt-4">
                  {w}
                </Alert>
              ))}
              {app.missing.filter((m) => m !== "Tick all the declarations").length > 0 && (
                <Alert tone="info" title="Still to do" className="mt-4">
                  <ul className="list-disc pl-5">
                    {app.missing
                      .filter((m) => m !== "Tick all the declarations")
                      .map((m) => (
                        <li key={m}>{m}</li>
                      ))}
                  </ul>
                </Alert>
              )}
              <form onSubmit={onSubmit} className="mt-4 space-y-4">
                <fieldset className="space-y-3">
                  <legend className="mb-2 text-sm font-medium">Declarations</legend>
                  {Object.entries(app.declaration_texts).map(([key, label]) => (
                    <label key={key} className="flex items-start gap-2 text-sm">
                      <input type="checkbox" name={`decl-${key}`} defaultChecked={app.declarations.includes(key)} className="mt-0.5 size-4" />
                      {label}
                    </label>
                  ))}
                </fieldset>
                <p className="text-sm text-fg-muted">
                  {app.invoice
                    ? "You have already been invoiced for the application fee, so no new invoice is sent."
                    : "After you submit, we email an invoice for the application fee."}{" "}
                  You can&apos;t change your answers while we review them, unless we send the application back to you.
                </p>
                <div className="flex gap-3">
                  <Button variant="ghost" onClick={() => goToStep(3)} disabled={pending}>
                    Back
                  </Button>
                  <Button type="submit" disabled={pending}>
                    {pending ? "Submitting…" : "Submit application"}
                  </Button>
                </div>
              </form>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
