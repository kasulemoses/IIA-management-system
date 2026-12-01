import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";

import { SystemStatus, SystemStatusSkeleton } from "./system-status";

const areas: { title: string; description: string; href?: string }[] = [
  {
    title: "Events",
    description: "Conferences, workshops and CPD seminars with member and non-member pricing.",
    href: "/events",
  },
  {
    title: "Membership",
    description: "Apply online, upload documents, renew and track your standing.",
    href: "/apply",
  },
  {
    title: "Member portal",
    description: "Your status, invoices, receipts, tickets, notices and support requests.",
    href: "/portal",
  },
  {
    title: "Staff back-office",
    description: "Members, payments, events, check-in and support in one place.",
    href: "/staff",
  },
];

export default function HomePage() {
  return (
    <div className="mx-auto max-w-6xl px-6 py-12">
      <section className="max-w-2xl">
        <Badge tone="brand">In development</Badge>
        <h1 className="mt-4 text-3xl font-semibold tracking-tight text-brand-900 sm:text-4xl">
          IIA Uganda Management System
        </h1>
        <p className="mt-3 text-fg-muted">
          One system for membership, billing, events and CPD for the Institute of Internal
          Auditors Uganda.
        </p>
      </section>

      <div className="mt-10 grid gap-6 lg:grid-cols-3">
        <section aria-label="Planned areas" className="grid gap-4 sm:grid-cols-2 lg:col-span-2">
          {areas.map((area) => {
            const card = (
              <Card className={area.href ? "h-full transition-shadow hover:shadow-md" : "h-full"}>
                <div className="flex items-start justify-between gap-2">
                  <CardTitle>{area.title}</CardTitle>
                  {area.href ? <Badge tone="success">Open</Badge> : <Badge>Coming soon</Badge>}
                </div>
                <CardDescription>{area.description}</CardDescription>
              </Card>
            );
            return area.href ? (
              <Link key={area.title} href={area.href}>
                {card}
              </Link>
            ) : (
              <div key={area.title}>{card}</div>
            );
          })}
        </section>

        <aside>
          <Suspense fallback={<SystemStatusSkeleton />}>
            <SystemStatus />
          </Suspense>
        </aside>
      </div>
    </div>
  );
}
