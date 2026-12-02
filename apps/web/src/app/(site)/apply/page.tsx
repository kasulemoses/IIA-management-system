import type { Metadata } from "next";
import { Suspense } from "react";

import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/page-header";
import { apiFetch } from "@/lib/api/client";
import type { PublicCategory } from "@/lib/api/types";
import { formatMoney } from "@/lib/money";

import { ResumeForm, StartForm } from "./start-forms";

export const metadata: Metadata = {
  title: "Apply for membership",
  description: "Apply online to become a member of the Institute of Internal Auditors Uganda.",
};

async function Categories() {
  const categories = await apiFetch<PublicCategory[]>("/public/membership-categories", { cache: "no-store" });
  return (
    <div className="grid gap-8 lg:grid-cols-5">
      <div className="space-y-6 lg:col-span-3">
        {categories.map((c) => (
          <Card key={c.id}>
            <CardTitle>{c.name}</CardTitle>
            {c.description && <CardDescription>{c.description}</CardDescription>}
            {c.requirements && (
              <p className="mt-3 text-sm">
                <span className="font-medium">Who can apply: </span>
                {c.requirements}
              </p>
            )}
            <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-1 text-sm">
              {c.joining_fee && (
                <div>
                  <dt className="inline text-fg-muted">Application fee: </dt>
                  <dd className="inline font-medium">{formatMoney(c.joining_fee, c.currency)}</dd>
                </div>
              )}
              {c.annual_fee && (
                <div>
                  <dt className="inline text-fg-muted">Annual subscription (June–May): </dt>
                  <dd className="inline font-medium">{formatMoney(c.annual_fee, c.currency)}</dd>
                </div>
              )}
            </dl>
          </Card>
        ))}
        <Card>
          <CardTitle>What you will need</CardTitle>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-sm">
            <li>A passport-size photo (JPG or PNG)</li>
            <li>Your highest academic certificate (PDF or a clear photo)</li>
            <li>A reference letter from your supervisor or an IIA Uganda member</li>
            <li>Your national ID or passport number</li>
          </ul>
          <p className="mt-3 text-sm text-fg-muted">
            You can save and come back at any time with the link we email you. After you submit, we
            send an invoice for the application fee and aim to decide within 7 days. Your annual
            subscription is invoiced once you are approved. Former members don&apos;t need to apply
            again: contact the secretariat to reactivate your membership.
          </p>
        </Card>
      </div>
      <div className="order-first space-y-6 lg:order-none lg:col-span-2">
        <Card>
          <CardTitle>Start your application</CardTitle>
          <div className="mt-4">
            <StartForm categories={categories} />
          </div>
        </Card>
        <Card>
          <CardTitle>Already started?</CardTitle>
          <CardDescription>We&apos;ll email you a fresh link to your application.</CardDescription>
          <div className="mt-4">
            <ResumeForm />
          </div>
        </Card>
      </div>
    </div>
  );
}

export default function ApplyPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <h1 className="text-3xl font-semibold tracking-tight text-brand-900">Apply for membership</h1>
      <p className="mt-2 max-w-2xl text-fg-muted">
        Join the Institute of Internal Auditors Uganda. IIA Uganda reviews your application and
        registers you with IIA Global, which issues your membership number.
      </p>
      <div className="mt-8">
        <Suspense fallback={<Skeleton rows={4} />}>
          <Categories />
        </Suspense>
      </div>
    </div>
  );
}
