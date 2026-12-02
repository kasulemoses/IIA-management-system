import type { LucideIcon } from "lucide-react";
import { ArrowRight, BadgeCheck, CalendarDays, GraduationCap, Receipt, ShieldCheck, UserPlus } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { buttonClasses } from "@/components/ui/button";
import { apiFetch } from "@/lib/api/client";
import type { PublicEventSummary } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { MODE_LABELS } from "@/lib/events";
import { formatDateRange } from "@/lib/format";

const HERO_BUTTON =
  "inline-flex h-11 items-center justify-center rounded-lg px-5 text-sm font-medium transition-colors " +
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60 focus-visible:ring-offset-2 focus-visible:ring-offset-navy-950";

const PATHS: { title: string; description: string; href: string; cta: string; icon: LucideIcon }[] = [
  {
    title: "Become a member",
    description: "Apply online, upload your documents and follow your application as it is reviewed.",
    href: "/apply",
    cta: "Start an application",
    icon: UserPlus,
  },
  {
    title: "Attend an event",
    description: "Conferences, workshops and CPD seminars, with member rates for those in good standing.",
    href: "/events",
    cta: "See upcoming events",
    icon: CalendarDays,
  },
  {
    title: "Check a membership",
    description: "Employers and partners can confirm that someone is a member in good standing.",
    href: "/verify",
    cta: "Check a membership",
    icon: BadgeCheck,
  },
];

const PORTAL_FEATURES: { icon: LucideIcon; text: string }[] = [
  { icon: ShieldCheck, text: "Your standing, membership card and good-standing letters" },
  { icon: Receipt, text: "Invoices, receipts and online renewals" },
  { icon: GraduationCap, text: "Event tickets and CPD records" },
];

async function UpcomingEvents() {
  const events = await apiFetch<PublicEventSummary[]>("/public/events", { cache: "no-store" }).catch(
    () => [] as PublicEventSummary[],
  );
  if (events.length === 0) return null;
  return (
    <section className="mx-auto max-w-6xl px-4 pt-16 sm:px-6" aria-labelledby="upcoming">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-brand-600">What&apos;s on</p>
          <h2 id="upcoming" className="mt-1 text-2xl font-semibold tracking-tight text-brand-950">
            Upcoming events
          </h2>
        </div>
        <Link href="/events" className="inline-flex items-center gap-1 text-sm font-medium text-brand-700 hover:text-brand-900">
          All events <ArrowRight className="size-3.5" aria-hidden />
        </Link>
      </div>
      <ul className="mt-6 grid gap-4 md:grid-cols-3">
        {events.slice(0, 3).map((e) => (
          <li key={e.slug}>
            <Link
              href={`/events/${e.slug}`}
              className="group flex h-full flex-col rounded-card border border-border/80 bg-surface p-5 transition hover:-translate-y-0.5 hover:border-brand-200 hover:shadow-md"
            >
              <p className="text-sm font-medium text-brand-700">{formatDateRange(e.starts_at, e.ends_at)}</p>
              <p className="mt-1.5 font-semibold text-fg group-hover:text-brand-800">{e.title}</p>
              <p className="mt-1 text-sm text-fg-muted">
                {e.venue_name ?? MODE_LABELS[e.mode]}
                {e.cpd_hours && ` · ${Number(e.cpd_hours)} CPD hours`}
              </p>
              <span className="mt-auto pt-4 text-sm font-medium text-brand-700">
                {e.registration_open ? "Register" : "Details"} →
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function HomePage() {
  return (
    <>
      <section className="relative isolate overflow-hidden bg-navy-950 text-white">
        <div
          aria-hidden
          className="absolute inset-0 -z-10 bg-[radial-gradient(60rem_30rem_at_80%_-10%,var(--color-navy-600),transparent_60%),radial-gradient(40rem_20rem_at_0%_110%,var(--color-navy-800),transparent_70%)] opacity-80"
        />
        <div
          aria-hidden
          className="absolute inset-0 -z-10 bg-[linear-gradient(to_right,rgb(255_255_255/0.04)_1px,transparent_1px),linear-gradient(to_bottom,rgb(255_255_255/0.04)_1px,transparent_1px)] bg-[size:48px_48px] [mask-image:linear-gradient(to_bottom,black,transparent)]"
        />
        <div className="mx-auto max-w-6xl px-4 py-20 sm:px-6 sm:py-28">
          <p className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-navy-100 ring-1 ring-white/15">
            Institute of Internal Auditors Uganda
          </p>
          <h1 className="mt-6 max-w-3xl text-4xl font-semibold tracking-tight text-balance sm:text-5xl">
            Membership, events and professional development in one place
          </h1>
          <p className="mt-5 max-w-2xl text-lg text-navy-100">
            Join the institute, renew your membership, register for events and keep your CPD on record.
          </p>
          <div className="mt-9 flex flex-wrap gap-3">
            <Link href="/apply" className={cn(HERO_BUTTON, "bg-white text-navy-900 shadow-sm hover:bg-navy-50")}>
              Become a member
            </Link>
            <Link
              href="/portal"
              className={cn(HERO_BUTTON, "border border-white/25 bg-white/5 text-white hover:border-white/40 hover:bg-white/10")}
            >
              Member sign in
            </Link>
          </div>
        </div>
      </section>

      <section className="relative mx-auto -mt-10 max-w-6xl px-4 sm:px-6" aria-label="Get started">
        <ul className="grid gap-4 md:grid-cols-3">
          {PATHS.map(({ title, description, href, cta, icon: Icon }) => (
            <li key={href}>
              <Link
                href={href}
                className="group flex h-full flex-col rounded-card border border-border/80 bg-surface p-6 shadow-lg shadow-black/5 transition hover:-translate-y-0.5 hover:border-brand-200 hover:shadow-xl"
              >
                <span className="grid size-10 place-items-center rounded-lg bg-brand-50 text-brand-700 ring-1 ring-brand-100">
                  <Icon className="size-5" aria-hidden />
                </span>
                <h2 className="mt-4 font-semibold text-fg">{title}</h2>
                <p className="mt-1.5 text-sm text-fg-muted">{description}</p>
                <span className="mt-auto inline-flex items-center gap-1 pt-5 text-sm font-medium text-brand-700">
                  {cta}
                  <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <Suspense fallback={null}>
        <UpcomingEvents />
      </Suspense>

      <section className="mx-auto max-w-6xl px-4 pt-16 sm:px-6">
        <div className="grid items-center gap-8 rounded-2xl border border-brand-100 bg-brand-50/70 p-8 md:grid-cols-2 md:p-10">
          <div>
            <p className="text-sm font-semibold text-brand-600">For members</p>
            <h2 className="mt-1 text-2xl font-semibold tracking-tight text-brand-950">Your membership, online</h2>
            <p className="mt-2 text-fg-muted">
              Already a member? Activate your portal account with the email the institute has on record.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link href="/portal" className={buttonClasses("primary")}>
                Go to the member portal
              </Link>
              <Link href="/activate" className={buttonClasses("secondary")}>
                Activate my account
              </Link>
            </div>
          </div>
          <ul className="space-y-3">
            {PORTAL_FEATURES.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-3 rounded-xl bg-surface p-4 text-sm font-medium text-fg shadow-xs ring-1 ring-border/70">
                <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-white">
                  <Icon className="size-[18px]" aria-hidden />
                </span>
                {text}
              </li>
            ))}
          </ul>
        </div>
      </section>
    </>
  );
}
