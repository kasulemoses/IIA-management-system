import type { CpdYear } from "@/lib/api/types";

import { hours } from "./labels";

/** Approved hours against the yearly target, with pending hours shown separately. */
export function CpdProgress({ data }: { data: CpdYear }) {
  const approved = Number(data.approved);
  const pending = Number(data.pending);
  if (!data.target) {
    return (
      <div>
        <p className="text-3xl font-semibold tabular-nums">{hours(approved)}</p>
        <p className="text-sm text-fg-muted">
          approved hours in {data.year}
          {pending > 0 && `, ${hours(pending)} waiting for review`}. No yearly target has been set yet.
        </p>
      </div>
    );
  }
  const done = Math.min(100, (100 * approved) / data.target);
  const waiting = Math.min(100 - done, (100 * pending) / data.target);
  const met = approved >= data.target;
  return (
    <div>
      <p className="text-sm text-fg-muted">
        <span className="text-3xl font-semibold text-fg tabular-nums">{hours(approved)}</span> of {data.target} hours in{" "}
        {data.year}
      </p>
      <div
        className="mt-3 flex h-2.5 gap-0.5 overflow-hidden rounded-full bg-border/70"
        role="img"
        aria-label={`${hours(approved)} of ${data.target} hours approved, ${hours(pending)} waiting for review`}
      >
        {done > 0 && <div className="h-full rounded-full bg-brand-500" style={{ width: `${done}%` }} />}
        {waiting > 0 && <div className="h-full rounded-full bg-brand-500/35" style={{ width: `${waiting}%` }} />}
      </div>
      <p className="mt-2 text-sm">
        {met ? (
          <span className="font-medium text-success-700">Target met for {data.year}.</span>
        ) : (
          <>
            <span className="font-medium">{hours(data.remaining)} hours to go.</span>
            {pending > 0 && <span className="text-fg-muted"> {hours(pending)} more are waiting for review.</span>}
          </>
        )}
      </p>
    </div>
  );
}
