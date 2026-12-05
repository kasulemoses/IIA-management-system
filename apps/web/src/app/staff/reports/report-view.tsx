import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import type { ReportCell, ReportData, ReportKind } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { formatMoney } from "@/lib/money";

const NUMERIC: ReportKind[] = ["number", "money", "percent"];

export function formatCell(value: ReportCell | undefined, kind: ReportKind, bare = true): string {
  if (value === null || value === undefined || value === "") return "—";
  switch (kind) {
    case "money":
      return bare ? formatMoney(value).replace(/^UGX /, "") : formatMoney(value);
    case "number":
      // Decimal amounts arrive as strings like "12.50"; show them as 12.5.
      return Number.isFinite(Number(value)) ? Number(value).toLocaleString("en-US") : String(value);
    case "percent":
      return `${value}%`;
    case "date":
      return formatDate(String(value));
    default:
      return String(value);
  }
}

export function ReportView({ report }: { report: ReportData }) {
  return (
    <div className="space-y-8">
      {report.figures.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {report.figures.map((f) => (
            <Card key={f.label} className="p-4">
              <p className="text-sm text-fg-muted">{f.label}</p>
              <p className="mt-1 text-2xl font-semibold tracking-tight text-brand-950 tabular-nums">
                {formatCell(f.value, f.kind, false)}
              </p>
              {f.note && <p className="mt-0.5 text-xs text-fg-muted">{f.note}</p>}
            </Card>
          ))}
        </div>
      )}
      {report.notes.map((n) => (
        <Alert key={n} tone="warning">
          {n}
        </Alert>
      ))}
      {report.sections.map((s) => (
        <section key={s.title} aria-labelledby={`sec-${s.title}`}>
          <h2 id={`sec-${s.title}`} className="text-lg font-semibold text-brand-950">
            {s.title}
          </h2>
          {s.note && <p className="mb-2 text-sm text-fg-muted">{s.note}</p>}
          {s.rows.length === 0 ? (
            <div className="mt-2">
              <EmptyState title={s.empty} />
            </div>
          ) : (
            <div className="mt-2">
              <Table>
                <thead>
                  <tr>
                    {s.columns.map((c) => (
                      <Th key={c.key} className={cn(NUMERIC.includes(c.kind) && "text-right")}>
                        {c.label}
                      </Th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {s.rows.map((row, i) => (
                    <tr key={i}>
                      {s.columns.map((c) => (
                        <Td
                          key={c.key}
                          className={cn(
                            NUMERIC.includes(c.kind) && "text-right tabular-nums",
                            c.kind === "date" && "whitespace-nowrap",
                          )}
                        >
                          {formatCell(row[c.key], c.kind)}
                        </Td>
                      ))}
                    </tr>
                  ))}
                  {s.total && (
                    <tr className="bg-surface-muted font-semibold">
                      {s.columns.map((c) => (
                        <Td key={c.key} className={cn(NUMERIC.includes(c.kind) && "text-right tabular-nums")}>
                          {c.key in s.total! ? formatCell(s.total![c.key], c.kind) : ""}
                        </Td>
                      ))}
                    </tr>
                  )}
                </tbody>
              </Table>
              {s.truncated && (
                <p className="mt-2 text-xs text-fg-muted">
                  Only the first 500 rows are shown here. Download the Excel file for all of them.
                </p>
              )}
            </div>
          )}
        </section>
      ))}
    </div>
  );
}
