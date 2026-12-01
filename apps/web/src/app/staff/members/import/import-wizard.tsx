"use client";

import Link from "next/link";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/field";
import { Table, Td, Th } from "@/components/ui/table";
import { toApiError } from "@/lib/api/errors";
import type {
  ImportRowReport,
  MemberImportCheck,
  MemberImportPreview,
  MemberImportResult,
  MembershipCategory,
} from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";

const ACTION_TONES = { create: "success", update: "brand", unchanged: "neutral", error: "danger" } as const;
const ACTION_LABELS = { create: "New", update: "Update", unchanged: "No change", error: "Skipped" } as const;

async function upload<T>(path: string, file: File, extra: Record<string, string> = {}): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  for (const [k, v] of Object.entries(extra)) body.append(k, v);
  const response = await fetch(`/api/v1${path}`, {
    method: "POST",
    body,
    headers: { "X-Requested-With": "fetch" },
  });
  const json = await response.json();
  if (!response.ok) throw toApiError(response.status, json);
  return json as T;
}

export function ImportWizard({ categories }: { categories: MembershipCategory[] }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<MemberImportPreview | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [defaultCategory, setDefaultCategory] = useState("");
  const [check, setCheck] = useState<MemberImportCheck | null>(null);
  const [result, setResult] = useState<MemberImportResult | null>(null);
  const [filter, setFilter] = useState<"problems" | "all">("problems");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [fileKey, setFileKey] = useState(0);

  const extra = () => ({
    mapping: JSON.stringify(Object.fromEntries(Object.entries(mapping).filter(([, v]) => v))),
    ...(defaultCategory ? { default_category_id: defaultCategory } : {}),
  });

  async function step<T>(fn: () => Promise<T>): Promise<T | undefined> {
    setPending(true);
    setError(null);
    try {
      return await fn();
    } catch (err) {
      setError(errorMessage(err));
      return undefined;
    } finally {
      setPending(false);
    }
  }

  function reset() {
    setFile(null);
    setPreview(null);
    setCheck(null);
    setResult(null);
    setMapping({});
    setFileKey((k) => k + 1);
  }

  const rows: ImportRowReport[] =
    check?.rows.filter((r) => filter === "all" || r.action === "error" || r.warnings.length > 0) ?? [];

  if (result) {
    return (
      <Card className="max-w-2xl space-y-4">
        <Alert tone="success" title={`Imported ${result.filename}`}>
          {result.created_count} new members · {result.updated_count} updated · {result.skipped_count} rows skipped.
        </Alert>
        <div className="flex gap-2">
          <Link href="/staff/members" className="rounded-lg bg-brand-700 px-4 py-2 text-sm font-medium text-white">
            View members
          </Link>
          <Button variant="secondary" onClick={reset}>
            Import another file
          </Button>
        </div>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      {error && <Alert tone="danger">{error}</Alert>}

      <Card>
        <CardTitle>1. Choose the file</CardTitle>
        <CardDescription>
          Save the spreadsheet as CSV (Excel: File → Save As → CSV UTF-8). One row per member, with a header row.
        </CardDescription>
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <div className="w-full sm:w-96">
            <Field label="CSV file" htmlFor="file">
              <Input
                key={fileKey}
                id="file"
                type="file"
                accept=".csv,text/csv"
                className="py-1.5"
                onChange={(e) => {
                  setFile(e.target.files?.[0] ?? null);
                  setPreview(null);
                  setCheck(null);
                }}
              />
            </Field>
          </div>
          <Button
            variant="secondary"
            disabled={!file || pending}
            onClick={async () => {
              if (!file) return;
              const p = await step(() => upload<MemberImportPreview>("/member-imports/preview", file));
              if (p) {
                setPreview(p);
                setCheck(null);
                setMapping(Object.fromEntries(Object.entries(p.suggested_mapping).map(([k, v]) => [k, v ?? ""])));
              }
            }}
          >
            {pending && !preview ? "Reading…" : "Read columns"}
          </Button>
        </div>
      </Card>

      {preview && (
        <Card>
          <CardTitle>2. Match the columns</CardTitle>
          <CardDescription>
            {preview.row_count} rows found. We guessed where each piece of information is; correct anything that&apos;s
            wrong. You need either a full name column, or first and last name columns.
          </CardDescription>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(preview.labels).map(([field, label]) => (
              <Field key={field} label={label} htmlFor={`map-${field}`}>
                <Select
                  id={`map-${field}`}
                  value={mapping[field] ?? ""}
                  onChange={(e) => {
                    setMapping({ ...mapping, [field]: e.target.value });
                    setCheck(null);
                  }}
                >
                  <option value="">— not in file —</option>
                  {preview.headers.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </Select>
              </Field>
            ))}
            <Field label="Category when the file has none" htmlFor="default-category">
              <Select id="default-category" value={defaultCategory} onChange={(e) => setDefaultCategory(e.target.value)}>
                <option value="">— leave empty —</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <p className="mt-3 text-xs text-fg-muted">
            &ldquo;Paid until&rdquo; accepts an expiry date (31/05/2026) or a membership year (2025/26). It becomes a paid
            membership year, so each member&apos;s standing is correct straight away.
          </p>
          <Button
            className="mt-4"
            disabled={pending || !file}
            onClick={async () => {
              if (!file) return;
              const c = await step(() => upload<MemberImportCheck>("/member-imports/check", file, extra()));
              if (c) setCheck(c);
            }}
          >
            {pending && !check ? "Checking…" : "Check the file"}
          </Button>
        </Card>
      )}

      {check && (
        <Card>
          <CardTitle>3. Review</CardTitle>
          <CardDescription>Nothing has been saved yet.</CardDescription>
          <div className="mt-4 flex flex-wrap gap-2 text-sm">
            <Badge tone="success">{check.summary.create} new</Badge>
            <Badge tone="brand">{check.summary.update} updates</Badge>
            <Badge>{check.summary.unchanged} unchanged</Badge>
            <Badge tone="danger">{check.summary.error} will be skipped</Badge>
            <Badge tone="warning">{check.summary.warnings} with warnings</Badge>
          </div>
          <div className="mt-4 flex gap-2 text-sm">
            {(["problems", "all"] as const).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setFilter(f)}
                className={f === filter ? "font-medium text-brand-800 underline" : "text-fg-muted hover:text-fg"}
              >
                {f === "problems" ? "Rows with problems" : `All ${check.summary.rows} rows`}
              </button>
            ))}
          </div>
          <div className="mt-3 max-h-[28rem] overflow-y-auto">
            {rows.length === 0 ? (
              <p className="py-4 text-sm text-success-700">No problems found.</p>
            ) : (
              <Table>
                <thead>
                  <tr>
                    <Th>Row</Th>
                    <Th>Name</Th>
                    <Th>Result</Th>
                    <Th>Details</Th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.row}>
                      <Td className="text-fg-muted">{r.row}</Td>
                      <Td>{r.name}</Td>
                      <Td>
                        <Badge tone={ACTION_TONES[r.action]}>{ACTION_LABELS[r.action]}</Badge>
                      </Td>
                      <Td className="text-xs">
                        {r.errors.map((e) => (
                          <p key={e} className="text-danger-700">{e}</p>
                        ))}
                        {r.warnings.map((w) => (
                          <p key={w} className="text-warning-700">{w}</p>
                        ))}
                        {r.action === "update" && <p className="text-fg-muted">Changes: {r.changed.join(", ")}</p>}
                        {r.paid_year && <p className="text-fg-muted">Paid year {r.paid_year}</p>}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </div>
          <div className="mt-4 flex items-center gap-3">
            <Button
              disabled={pending || check.summary.create + check.summary.update === 0}
              onClick={async () => {
                if (!file) return;
                const r = await step(() => upload<MemberImportResult>("/member-imports", file, extra()));
                if (r) setResult(r);
              }}
            >
              {pending ? "Importing…" : `4. Import ${check.summary.create + check.summary.update} members`}
            </Button>
            {check.summary.error > 0 && (
              <p className="text-xs text-fg-muted">
                Rows marked &ldquo;Skipped&rdquo; are left out. Fix them in the file and import it again later; already
                imported members will just be updated.
              </p>
            )}
          </div>
        </Card>
      )}
    </div>
  );
}
