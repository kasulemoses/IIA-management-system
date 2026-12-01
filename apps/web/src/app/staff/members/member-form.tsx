"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { Member, MembershipCategory, OrganisationRecord } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";

const TEXT_FIELDS = [
  "iia_global_id", "title", "first_name", "other_names", "last_name", "email", "phone", "alt_phone",
  "gender", "date_of_birth", "nationality", "national_id", "address", "district", "employer_name",
  "job_title", "sector", "first_joined_on", "notes",
] as const;

export function MemberForm({
  member,
  categories,
  organisations,
}: {
  member?: Member;
  categories: MembershipCategory[];
  organisations: OrganisationRecord[];
}) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [existingId, setExistingId] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const body: Record<string, unknown> = {};
    for (const name of TEXT_FIELDS) {
      const value = String(f.get(name) ?? "").trim();
      body[name] = value || null;
    }
    body.category_id = f.get("category_id") || null;
    body.organisation_id = f.get("organisation_id") || null;
    body.newsletter_opt_in = f.get("newsletter_opt_in") === "on";
    setPending(true);
    setError(null);
    setExistingId(null);
    try {
      const saved = await apiFetch<Member>(member ? `/members/${member.id}` : "/members", {
        method: member ? "PATCH" : "POST",
        json: body,
      });
      window.scrollTo(0, 0);
      router.push(`/staff/members/${saved.id}`);
      router.refresh();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setExistingId((err.details as { member_id?: string } | null)?.member_id ?? null);
      }
      setError(errorMessage(err));
      setPending(false);
    }
  }

  const v = (name: keyof Member) => (member?.[name] as string | null | undefined) ?? "";

  return (
    <form onSubmit={onSubmit} className="max-w-4xl space-y-6">
      {error && (
        <Alert tone="danger">
          {error}{" "}
          {existingId && (
            <a href={`/staff/members/${existingId}`} className="underline">
              Open the existing member
            </a>
          )}
        </Alert>
      )}
      <Card>
        <CardTitle>Personal details</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-6">
          <div className="sm:col-span-1">
            <Field label="Title" htmlFor="title">
              <Input id="title" name="title" defaultValue={v("title")} placeholder="Mr, Dr…" />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="First name" htmlFor="first_name">
              <Input id="first_name" name="first_name" required defaultValue={v("first_name")} />
            </Field>
          </div>
          <div className="sm:col-span-1">
            <Field label="Other names" htmlFor="other_names">
              <Input id="other_names" name="other_names" defaultValue={v("other_names")} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Last name / surname" htmlFor="last_name">
              <Input id="last_name" name="last_name" required defaultValue={v("last_name")} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Gender" htmlFor="gender">
              <Select id="gender" name="gender" defaultValue={v("gender")}>
                <option value="">—</option>
                <option>Female</option>
                <option>Male</option>
              </Select>
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Date of birth" htmlFor="date_of_birth">
              <Input id="date_of_birth" name="date_of_birth" type="date" defaultValue={v("date_of_birth")} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Nationality" htmlFor="nationality">
              <Input id="nationality" name="nationality" defaultValue={v("nationality") || (member ? "" : "Ugandan")} />
            </Field>
          </div>
          <div className="sm:col-span-3">
            <Field label="National ID / passport no." htmlFor="national_id">
              <Input id="national_id" name="national_id" defaultValue={v("national_id")} />
            </Field>
          </div>
        </div>
      </Card>

      <Card>
        <CardTitle>Contact</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Email" htmlFor="email" hint="Used for invoices, receipts and notices.">
            <Input id="email" name="email" type="email" defaultValue={v("email")} />
          </Field>
          <Field label="Phone" htmlFor="phone">
            <Input id="phone" name="phone" defaultValue={v("phone")} />
          </Field>
          <Field label="Alternative phone" htmlFor="alt_phone">
            <Input id="alt_phone" name="alt_phone" defaultValue={v("alt_phone")} />
          </Field>
          <Field label="District / city" htmlFor="district">
            <Input id="district" name="district" defaultValue={v("district")} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Address" htmlFor="address">
              <Textarea id="address" name="address" defaultValue={v("address")} className="min-h-14" />
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" name="newsletter_opt_in" defaultChecked={member?.newsletter_opt_in} /> Agreed to
            receive newsletters
          </label>
        </div>
      </Card>

      <Card>
        <CardTitle>Membership & work</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Membership category" htmlFor="category_id">
            <Select id="category_id" name="category_id" defaultValue={member?.category?.id ?? categories[0]?.id ?? ""}>
              <option value="">—</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="IIA Global member ID" htmlFor="iia_global_id" hint="Issued by IIA Global; leave empty until known.">
            <Input id="iia_global_id" name="iia_global_id" defaultValue={v("iia_global_id")} />
          </Field>
          <Field label="Employer (organisation record)" htmlFor="organisation_id" hint="Needed to invoice the employer.">
            <Select id="organisation_id" name="organisation_id" defaultValue={member?.organisation?.id ?? ""}>
              <option value="">— none —</option>
              {organisations.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Employer name (as written)" htmlFor="employer_name">
            <Input id="employer_name" name="employer_name" defaultValue={v("employer_name")} />
          </Field>
          <Field label="Job title" htmlFor="job_title">
            <Input id="job_title" name="job_title" defaultValue={v("job_title")} />
          </Field>
          <Field label="Sector" htmlFor="sector">
            <Input id="sector" name="sector" defaultValue={v("sector")} placeholder="Banking, Government…" />
          </Field>
          <Field label="Member since" htmlFor="first_joined_on">
            <Input id="first_joined_on" name="first_joined_on" type="date" defaultValue={v("first_joined_on")} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Notes" htmlFor="notes">
              <Textarea id="notes" name="notes" defaultValue={v("notes")} />
            </Field>
          </div>
        </div>
      </Card>
      <Button type="submit" disabled={pending}>
        {pending ? "Saving…" : member ? "Save changes" : "Add member"}
      </Button>
    </form>
  );
}
