"use client";

import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/field";
import { toApiError } from "@/lib/api/errors";
import type { StatementImport, StatementPreview, StatementSource } from "@/lib/api/types";

import { useMutation } from "../../use-mutation";

const FIELD_LABELS: Record<string, string> = {
  date: "Date *",
  amount: "Amount received *",
  reference: "Transaction ID / reference",
  payer_name: "Payer name",
  payer_phone: "Payer phone",
  narration: "Narration / description",
};

export function StatementUpload() {
  const { run, pending, error, setError } = useMutation();
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState<StatementSource>("mtn");
  const [preview, setPreview] = useState<StatementPreview | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [result, setResult] = useState<StatementImport | null>(null);
  // Changing the key remounts the file input, clearing the chosen file after an import.
  const [fileInputKey, setFileInputKey] = useState(0);

  function body(extra: Record<string, string> = {}): FormData {
    const data = new FormData();
    if (file) data.append("file", file);
    for (const [k, v] of Object.entries(extra)) data.append(k, v);
    return data;
  }

  async function onPreview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    setResult(null);
    // Multipart upload: FormData goes straight to fetch (apiFetch sends JSON only).
    const res = await run(async () => {
      const response = await fetch("/api/v1/billing/statements/preview", {
        method: "POST",
        body: body(),
        headers: { "X-Requested-With": "fetch" },
      });
      const json = await response.json();
      if (!response.ok) throw toApiError(response.status, json);
      return json as StatementPreview;
    });
    if (res) {
      setPreview(res);
      setMapping(Object.fromEntries(Object.entries(res.suggested_mapping).map(([k, v]) => [k, v ?? ""])));
    }
  }

  async function onImport() {
    const res = await run(async () => {
      const response = await fetch("/api/v1/billing/statements", {
        method: "POST",
        body: body({ source, mapping: JSON.stringify(mapping) }),
        headers: { "X-Requested-With": "fetch" },
      });
      const json = await response.json();
      if (!response.ok) throw toApiError(response.status, json);
      return json as StatementImport;
    });
    if (res) {
      setResult(res);
      setPreview(null);
      setFile(null);
      setFileInputKey((k) => k + 1);
    }
  }

  return (
    <Card>
      <CardTitle>Import a statement</CardTitle>
      <CardDescription>
        Download the statement as CSV (from Excel: File → Save As → CSV). Re-importing the same transactions is safe;
        they are skipped.
      </CardDescription>
      <div className="mt-4 space-y-4">
        {error && <Alert tone="danger">{error}</Alert>}
        {result && (
          <Alert tone="success" title={`Imported ${result.filename}`}>
            {result.credit_count} payments received · {result.matched_count} matched automatically ·{" "}
            {result.duplicate_count} already imported.
          </Alert>
        )}
        <form onSubmit={onPreview} className="grid gap-4 sm:grid-cols-3 sm:items-end">
          <Field label="Statement from" htmlFor="source">
            <Select id="source" value={source} onChange={(e) => setSource(e.target.value as StatementSource)}>
              <option value="mtn">MTN Mobile Money</option>
              <option value="airtel">Airtel Money</option>
              <option value="bank">Bank</option>
            </Select>
          </Field>
          <Field label="CSV file" htmlFor="file">
            <Input
              key={fileInputKey}
              id="file"
              type="file"
              accept=".csv,text/csv"
              className="py-1.5"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setPreview(null);
                setError(null);
              }}
            />
          </Field>
          <Button type="submit" variant="secondary" disabled={!file || pending}>
            {pending && !preview ? "Reading…" : "Check columns"}
          </Button>
        </form>

        {preview && (
          <div className="space-y-4 rounded-lg border border-border p-4">
            <p className="text-sm">
              {preview.row_count} rows found. Check which column holds each piece of information:
            </p>
            <div className="grid gap-3 sm:grid-cols-3">
              {Object.keys(FIELD_LABELS).map((field) => (
                <Field key={field} label={FIELD_LABELS[field]} htmlFor={`map-${field}`}>
                  <Select
                    id={`map-${field}`}
                    value={mapping[field] ?? ""}
                    onChange={(e) => setMapping({ ...mapping, [field]: e.target.value })}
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
            </div>
            <details className="text-xs">
              <summary className="cursor-pointer text-brand-700">First rows of the file</summary>
              <pre className="mt-2 overflow-x-auto rounded bg-surface-muted p-2">
                {JSON.stringify(preview.sample, null, 2)}
              </pre>
            </details>
            <Button disabled={pending || !mapping.date || !mapping.amount} onClick={onImport}>
              {pending ? "Importing…" : "Import statement"}
            </Button>
          </div>
        )}
      </div>
    </Card>
  );
}
