import { CircleCheck } from "lucide-react";

import type { CpdYear } from "@/lib/api/types";
import { cn } from "@/lib/cn";

import { hours } from "./labels";

/**
 * Approved hours against the yearly target. Pending hours show as a lighter
 * segment, so members see what will count once reviewed.
 */
export function CpdProgress({ data, size = "lg" }: { data: CpdYear; size?: "lg" | "sm" }) {
  const approved = Number(data.approved);
  const pending = Number(data.pending);
  const big = size === "lg" ? "text-4xl" : "text-3xl";
  const waiting = pending > 0 && (
    <span className="text-fg-muted">
      {" "}
      {hours(pending)} more {pending === 1 ? "is" : "are"} waiting for review.
    </span>
  );

  if (!data.target) {
    return (
      <div>
        <p className="flex items-baseline gap-2">
          <span className={cn(big, "font-semibold tracking-tight tabular-nums")}>{hours(approved)}</span>
          <span className="text-sm text-fg-muted">CPD hours approved in {data.year}</span>
        </p>
        <p className="mt-2 text-sm text-fg-muted">
          No yearly target has been set yet.
          {waiting}
        </p>
      </div>
    );
  }

  const done = Math.min(100, (100 * approved) / data.target);
  const queued = Math.min(100 - done, (100 * pending) / data.target);
  const met = approved >= data.target;
  return (
    <div>
      <p className="flex flex-wrap items-baseline gap-x-2">
        <span className={cn(big, "font-semibold tracking-tight tabular-nums")}>{hours(approved)}</span>
        <span className="text-sm text-fg-muted">
          of {data.target} hours in {data.year}
        </span>
      </p>
      <div
        className="mt-3 flex h-2.5 overflow-hidden rounded-full bg-border/70"
        role="img"
        aria-label={`${hours(approved)} of ${data.target} hours approved, ${hours(pending)} waiting for review`}
      >
        {done > 0 && <div className={cn("h-full", met ? "bg-success-600" : "bg-brand-500")} style={{ width: `${done}%` }} />}
        {queued > 0 && (
          <div className="h-full border-l-2 border-surface bg-brand-500/35" style={{ width: `${queued}%` }} />
        )}
      </div>
      <p className="mt-2 text-sm">
        {met ? (
          <span className="inline-flex items-center gap-1.5 font-medium text-success-700">
            <CircleCheck className="size-4" aria-hidden /> Target met for {data.year}.
          </span>
        ) : (
          <>
            <span className="font-medium">{hours(data.remaining)} hours to go.</span>
            {waiting}
          </>
        )}
      </p>
    </div>
  );
}
