"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/field";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { BulkPreview, BulkResult, YearRef } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { formatMoney } from "@/lib/money";

import { useMutation } from "../use-mutation";

const STATUS_CHOICES = [
  { value: "active", label: "Active" },
  { value: "grace", label: "In grace period" },
  { value: "expired", label: "Not in good standing" },
  { value: "lapsed", label: "Lapsed (reactivation fee added)" },
] as const;

export function BulkBilling({ years }: { years: YearRef[] }) {
  const router = useRouter();
  const [yearStart, setYearStart] = useState(years[years.length - 1].start);
  const [statuses, setStatuses] = useState<string[]>(["active", "grace", "expired"]);
  const [preview, setPreview] = useState<BulkPreview | null>(null);
  const [result, setResult] = useState<BulkResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { confirm } = useConfirm();

  function reset() {
    setPreview(null);
    setResult(null);
    setError(null);
  }

  async function check() {
    reset();
    setBusy(true);
    try {
      setPreview(await apiFetch<BulkPreview>("/renewals/preview", { method: "POST", json: { year_start: yearStart, statuses } }));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  /** Bills in batches of 100 so each request stays short, until none are left. */
  async function billAll() {
    const ok = await confirm({
      title: `Create and email ${preview?.to_bill ?? 0} invoice(s) for ${preview?.year.label ?? "this year"}?`,
      message: "Each member is emailed their subscription invoice. Invoices can only be voided with a second person's approval.",
      confirmLabel: "Create and email invoices",
    });
    if (!ok) return;
    setBusy(true);
    setError(null);
    const total: BulkResult = { billed: [], failed: [], remaining: 0 };
    try {
      for (let round = 0; round < 50; round++) {
        const batch = await apiFetch<BulkResult>("/renewals/bill", {
          method: "POST",
          json: { year_start: yearStart, statuses, limit: 100 },
        });
        total.billed.push(...batch.billed);
        total.failed.push(...batch.failed);
        total.remaining = batch.remaining;
        setResult({ ...total });
        if (batch.remaining === 0 || batch.billed.length === 0) break;
      }
      setPreview(null);
      router.refresh();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-6">
        <Field label="Membership year" htmlFor="bulk-year">
          <Select
            id="bulk-year"
            value={yearStart}
            onChange={(e) => {
              setYearStart(e.target.value);
              reset();
            }}
          >
            {years.map((y) => (
              <option key={y.start} value={y.start}>
                {y.label}
              </option>
            ))}
          </Select>
        </Field>
        <fieldset>
          <legend className="mb-1.5 text-sm font-medium">Members who are</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {STATUS_CHOICES.map((s) => (
              <label key={s.value} className="flex items-center gap-1.5 text-sm">
                <input
                  type="checkbox"
                  className="size-4"
                  checked={statuses.includes(s.value)}
                  onChange={(e) => {
                    setStatuses(e.target.checked ? [...statuses, s.value] : statuses.filter((x) => x !== s.value));
                    reset();
                  }}
                />
                {s.label}
              </label>
            ))}
          </div>
        </fieldset>
        <Button variant="secondary" disabled={busy || statuses.length === 0} onClick={() => void check()}>
          Check who would be billed
        </Button>
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
      {preview && (
        <Alert tone="info" title={`${preview.to_bill} member(s) to bill for ${preview.year.label}`}>
          <p>
            {preview.already_billed} already billed or paid · {preview.no_category} without a category (skipped) ·{" "}
            {preview.other_status} in other statuses.
          </p>
          {preview.sample.length > 0 && (
            <p className="mt-1 text-xs">
              For example: {preview.sample.join(", ")}
              {preview.to_bill > preview.sample.length ? "…" : ""}
            </p>
          )}
          {preview.to_bill > 0 && (
            <Button className="mt-3" size="sm" disabled={busy} onClick={() => void billAll()}>
              {busy ? "Billing…" : `Create and email ${preview.to_bill} invoice(s)`}
            </Button>
          )}
        </Alert>
      )}
      {result && (
        <Alert tone={result.failed.length ? "warning" : "success"} title={`${result.billed.length} invoice(s) created`}>
          {result.billed.length > 0 && (
            <p>
              Total{" "}
              {formatMoney(
                result.billed.reduce((sum, b) => sum + Number(b.total), 0),
                "UGX",
              )}
              .
            </p>
          )}
          {result.failed.map((f) => (
            <p key={f.member_id}>
              {f.member_name}: {f.reason}
            </p>
          ))}
          {result.remaining > 0 && <p>{result.remaining} still to bill. Run it again to continue.</p>}
        </Alert>
      )}
    </div>
  );
}

export function SendReminders({ count }: { count: number }) {
  const { run, pending, error } = useMutation();
  const { confirm } = useConfirm();
  const [sent, setSent] = useState<number | null>(null);
  return (
    <div className="text-right">
      <Button
        size="sm"
        disabled={pending}
        onClick={async () => {
          const ok = await confirm({
            title: `Send ${count} renewal reminder(s) now?`,
            message: "Each member on the list is emailed today's reminder. Each reminder is only ever sent once.",
            confirmLabel: "Send reminders",
          });
          if (!ok) return;
          const r = await run(() => apiFetch<{ sent: number }>("/renewals/reminders/send", { method: "POST" }));
          if (r) setSent(r.sent);
        }}
      >
        {pending ? "Sending…" : `Send ${count} now`}
      </Button>
      {error && <p className="mt-1 text-sm text-danger-700">{error}</p>}
      {sent !== null && <p className="mt-1 text-sm text-success-700">{sent} sent.</p>}
    </div>
  );
}
