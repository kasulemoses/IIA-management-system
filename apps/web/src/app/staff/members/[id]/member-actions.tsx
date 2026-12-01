"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { InvoiceSummary, Lifecycle, Member, MembershipPeriod } from "@/lib/api/types";
import { formatMoney } from "@/lib/money";

import { useMutation } from "../../use-mutation";

type Panel = "bill" | "past" | "status" | null;

export function MemberActions({
  member,
  canBill,
  canManage,
}: {
  member: Member;
  canBill: boolean;
  canManage: boolean;
}) {
  const { run, pending, error, setError } = useMutation();
  const [panel, setPanel] = useState<Panel>(null);
  const [billed, setBilled] = useState<{ invoice: InvoiceSummary; period: MembershipPeriod; notes: string[] } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const isMember = member.lifecycle === "member";

  if (!canBill && !canManage) return null;

  function open(p: Panel) {
    setPanel(panel === p ? null : p);
    setError(null);
    setNotice(null);
    setBilled(null);
  }

  async function bill(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const joining = String(f.get("include_joining_fee"));
    const result = await run(() =>
      apiFetch<{ invoice: InvoiceSummary; period: MembershipPeriod; notes: string[] }>(`/members/${member.id}/bill`, {
        method: "POST",
        json: {
          year_start: f.get("year_start") || null,
          bill_organisation: f.get("bill_organisation") === "on",
          include_joining_fee: joining === "auto" ? null : joining === "yes",
          issue: f.get("issue") === "on",
        },
      }),
    );
    if (result) {
      setBilled(result);
      setPanel(null);
    }
  }

  async function recordPast(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const ok = await run(async () => {
      await apiFetch(`/members/${member.id}/periods`, {
        method: "POST",
        json: { year_start: f.get("year_start"), reason: f.get("reason") },
      });
      return true;
    });
    if (ok) {
      setNotice("Sent for approval. The year is recorded once another administrator or manager approves it.");
      setPanel(null);
    }
  }

  async function changeStatus(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const ok = await run(async () => {
      await apiFetch(`/members/${member.id}/lifecycle`, {
        method: "POST",
        json: { lifecycle: f.get("lifecycle") as Lifecycle, reason: f.get("reason") },
      });
      return true;
    });
    if (ok) setPanel(null);
  }

  return (
    <Card>
      <CardTitle>Actions</CardTitle>
      <div className="mt-4 space-y-3">
        {error && <Alert tone="danger">{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
        {billed && (
          <Alert tone="success" title={`Invoice ${billed.invoice.number ?? "draft"} created for ${billed.period.label}`}>
            {formatMoney(billed.invoice.total, billed.invoice.currency)}
            {billed.invoice.status === "issued" && billed.invoice.customer_email && ` · emailed to ${billed.invoice.customer_email}`}.
            {billed.notes.map((n) => (
              <span key={n} className="block">{n}</span>
            ))}{" "}
            <Link href={`/staff/billing/invoices/${billed.invoice.id}`} className="underline">
              Open invoice
            </Link>
          </Alert>
        )}

        {canBill && isMember && (
          <>
            <Button className="w-full" onClick={() => open("bill")} disabled={pending}>
              Bill membership year
            </Button>
            {panel === "bill" && (
              <form onSubmit={bill} className="space-y-3 rounded-lg border border-border p-3">
                <Field
                  label="Membership year (any date in it)"
                  htmlFor="bill-year"
                  hint="Leave empty for the year that's due: the current one, or the next if this one is paid."
                >
                  <Input id="bill-year" name="year_start" type="date" />
                </Field>
                <Field label="Joining fee" htmlFor="bill-joining" hint="Automatic adds it for a member's first year only.">
                  <Select id="bill-joining" name="include_joining_fee" defaultValue="auto">
                    <option value="auto">Automatic</option>
                    <option value="yes">Include</option>
                    <option value="no">Don&apos;t include</option>
                  </Select>
                </Field>
                {member.organisation && (
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" name="bill_organisation" /> Invoice {member.organisation.name} instead
                  </label>
                )}
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" name="issue" defaultChecked /> Issue now and email the invoice
                </label>
                <p className="text-xs text-fg-muted">The reactivation fee is added automatically if the membership has lapsed.</p>
                <Button type="submit" size="sm" disabled={pending}>
                  {pending ? "Creating…" : "Create invoice"}
                </Button>
              </form>
            )}
          </>
        )}

        {canManage && (
          <>
            <Button variant="secondary" className="w-full" onClick={() => open("past")} disabled={pending}>
              Record a year paid elsewhere
            </Button>
            {panel === "past" && (
              <form onSubmit={recordPast} className="space-y-3 rounded-lg border border-border p-3">
                <p className="text-xs text-fg-muted">
                  For years paid before this system (e.g. recorded in the ERP). A second person must approve.
                </p>
                <Field label="Any date in that membership year" htmlFor="past-year">
                  <Input id="past-year" name="year_start" type="date" required />
                </Field>
                <Field label="Evidence / reason" htmlFor="past-reason">
                  <Textarea id="past-reason" name="reason" required minLength={3} placeholder="e.g. ERP receipt 4512" className="min-h-14" />
                </Field>
                <Button type="submit" size="sm" disabled={pending}>
                  Send for approval
                </Button>
              </form>
            )}

            <Button variant="secondary" className="w-full" onClick={() => open("status")} disabled={pending}>
              Change membership status
            </Button>
            {panel === "status" && (
              <form onSubmit={changeStatus} className="space-y-3 rounded-lg border border-border p-3">
                <Field label="Status" htmlFor="lc">
                  <Select id="lc" name="lifecycle" defaultValue={isMember ? "suspended" : "member"}>
                    <option value="member">Member (standing from payments)</option>
                    <option value="suspended">Suspended</option>
                    <option value="resigned">Resigned</option>
                    <option value="deceased">Deceased</option>
                  </Select>
                </Field>
                <Field label="Reason" htmlFor="lc-reason">
                  <Textarea id="lc-reason" name="reason" required minLength={3} className="min-h-14" />
                </Field>
                <Button type="submit" size="sm" disabled={pending}>
                  Save status
                </Button>
              </form>
            )}
          </>
        )}
      </div>
    </Card>
  );
}
