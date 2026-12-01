import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/page-header";
import type { EventSession } from "@/lib/api/types";
import { AUDIENCE_LABELS, MODE_LABELS } from "@/lib/events";
import { eventMetadata, loadPublicEvent } from "@/lib/public-events";
import { formatDate, formatDateRange, formatDayLong, formatTime, kampalaDayKey } from "@/lib/format";
import { formatMoney } from "@/lib/money";


export async function generateMetadata(props: PageProps<"/events/[slug]">): Promise<Metadata> {
  const { slug } = await props.params;
  const meta = await eventMetadata(slug);
  return { ...meta, title: meta.title };
}

function groupByDay(sessions: EventSession[]): [string, EventSession[]][] {
  const days = new Map<string, EventSession[]>();
  for (const s of sessions) {
    const key = kampalaDayKey(s.starts_at);
    days.set(key, [...(days.get(key) ?? []), s]);
  }
  return [...days.entries()];
}

function TextBlock({ title, text }: { title: string; text: string | null }) {
  if (!text) return null;
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold">{title}</h2>
      <p className="whitespace-pre-line text-sm text-fg-muted">{text}</p>
    </section>
  );
}

async function EventDetail({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const e = await loadPublicEvent(slug);
  const days = groupByDay(e.sessions);

  return (
    <>
      <div className="bg-gradient-to-r from-brand-900 to-brand-600 text-white">
        <div className="mx-auto max-w-6xl px-6 py-12">
          <p className="text-sm text-white/80">
            <Link href="/events" className="hover:underline">
              Events
            </Link>{" "}
            / {e.title}
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">{e.title}</h1>
          {e.theme && <p className="mt-2 text-lg italic text-white/90">{e.theme}</p>}
          <div className="mt-4 flex flex-wrap gap-x-6 gap-y-1 text-sm text-white/90">
            <span>{formatDateRange(e.starts_at, e.ends_at)}</span>
            <span>{e.venue_name ?? MODE_LABELS[e.mode]}</span>
            {e.cpd_hours && <span>{Number(e.cpd_hours)} CPD hours</span>}
          </div>
        </div>
      </div>

      <div className="mx-auto grid max-w-6xl gap-8 px-6 py-10 lg:grid-cols-3">
        <div className="min-w-0 space-y-8 lg:col-span-2">
          {e.banner_url && (
            // eslint-disable-next-line @next/next/no-img-element -- external banner URL
            <img src={e.banner_url} alt="" className="w-full rounded-card object-cover" />
          )}
          {e.description && <p className="whitespace-pre-line text-fg">{e.description}</p>}

          {days.length > 0 && (
            <section>
              <h2 className="mb-3 text-lg font-semibold">Programme</h2>
              <div className="space-y-6">
                {days.map(([key, sessions]) => (
                  <div key={key}>
                    <h3 className="mb-2 text-sm font-semibold text-brand-800">{formatDayLong(sessions[0].starts_at)}</h3>
                    <ul className="divide-y divide-border rounded-card border border-border bg-surface">
                      {sessions.map((s) => (
                        <li key={s.id} className="flex gap-4 px-4 py-3 text-sm">
                          <span className="w-28 shrink-0 font-mono text-xs text-fg-muted">
                            {formatTime(s.starts_at)}–{formatTime(s.ends_at)}
                          </span>
                          <span>
                            <span className="font-medium">{s.title}</span>
                            {s.speakers && <span className="block text-fg-muted">{s.speakers}</span>}
                            {(s.track || s.room) && (
                              <span className="block text-xs text-fg-muted">{[s.track, s.room].filter(Boolean).join(" · ")}</span>
                            )}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </section>
          )}

          {e.speakers.length > 0 && (
            <section>
              <h2 className="mb-3 text-lg font-semibold">Speakers</h2>
              <div className="grid gap-4 sm:grid-cols-2">
                {e.speakers.map((s) => (
                  <Card key={s.id} className="flex gap-4 p-4">
                    {s.photo_url && (
                      // eslint-disable-next-line @next/next/no-img-element -- external photo URL
                      <img src={s.photo_url} alt="" className="size-16 rounded-full object-cover" />
                    )}
                    <div>
                      <p className="font-medium">{s.name}</p>
                      <p className="text-sm text-fg-muted">{[s.role, s.organisation].filter(Boolean).join(", ")}</p>
                      {s.bio && <p className="mt-1 text-xs text-fg-muted">{s.bio}</p>}
                    </div>
                  </Card>
                ))}
              </div>
            </section>
          )}

          {e.sponsors.length > 0 && (
            <section>
              <h2 className="mb-3 text-lg font-semibold">Sponsors & exhibitors</h2>
              <div className="flex flex-wrap gap-4">
                {e.sponsors.map((s) => (
                  <a
                    key={s.id}
                    href={s.website ?? undefined}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-3 rounded-card border border-border bg-surface px-4 py-3"
                  >
                    {s.logo_url && (
                      // eslint-disable-next-line @next/next/no-img-element -- external logo URL
                      <img src={s.logo_url} alt="" className="h-10 w-auto" />
                    )}
                    <span className="text-sm">
                      <span className="block font-medium">{s.name}</span>
                      {s.tier && <span className="text-xs text-fg-muted">{s.tier}</span>}
                    </span>
                  </a>
                ))}
              </div>
            </section>
          )}

          <TextBlock title="Accommodation" text={e.accommodation_info} />
          <TextBlock title="Accessibility" text={e.accessibility_info} />
          <TextBlock title="Terms" text={e.terms} />
        </div>

        <aside className="space-y-6">
          <Card>
            <CardTitle>Tickets</CardTitle>
            <ul className="mt-3 space-y-3">
              {e.tickets.map((t) => (
                <li key={t.id} className="flex items-start justify-between gap-3 text-sm">
                  <span>
                    <span className="font-medium">{t.name}</span>
                    <span className="block text-xs text-fg-muted">{AUDIENCE_LABELS[t.audience]}</span>
                    {t.sales_end_at && <span className="block text-xs text-warning-700">Until {formatDate(t.sales_end_at)}</span>}
                  </span>
                  <span className="whitespace-nowrap text-right font-semibold">
                    {Number(t.price) === 0 ? "Free" : formatMoney(t.price, t.currency)}
                    {t.sold_out && <Badge className="ml-1">Sold out</Badge>}
                  </span>
                </li>
              ))}
            </ul>
            <div className="mt-5">
              {e.registration_open ? (
                <Link href={`/events/${e.slug}/register`} className={`${buttonClasses()} w-full`}>
                  Register
                </Link>
              ) : (
                <p className="rounded-lg bg-surface-muted px-3 py-2 text-center text-sm text-fg-muted">
                  {e.registration_closed_reason ?? "Registration is closed."}
                </p>
              )}
              {e.registration_closes_at && e.registration_open && (
                <p className="mt-2 text-center text-xs text-fg-muted">Registration closes {formatDate(e.registration_closes_at)}</p>
              )}
              <p className="mt-2 text-center text-xs text-fg-muted">Register now and pay later by invoice.</p>
            </div>
          </Card>

          {(e.venue_name || e.venue_address) && (
            <Card>
              <CardTitle>Venue</CardTitle>
              <p className="mt-2 text-sm">{e.venue_name}</p>
              {e.venue_address && <p className="whitespace-pre-line text-sm text-fg-muted">{e.venue_address}</p>}
              {e.map_url && (
                <a href={e.map_url} target="_blank" rel="noreferrer" className="mt-2 inline-block text-sm text-brand-700 hover:underline">
                  Open map →
                </a>
              )}
            </Card>
          )}

          {(e.contact_name || e.contact_email || e.contact_phone) && (
            <Card>
              <CardTitle>Questions?</CardTitle>
              <p className="mt-2 text-sm">{e.contact_name}</p>
              {e.contact_email && (
                <a href={`mailto:${e.contact_email}`} className="block text-sm text-brand-700 hover:underline">
                  {e.contact_email}
                </a>
              )}
              {e.contact_phone && <p className="text-sm text-fg-muted">{e.contact_phone}</p>}
            </Card>
          )}
        </aside>
      </div>
    </>
  );
}

export default function EventPage(props: PageProps<"/events/[slug]">) {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-6xl px-6 py-12">
          <Skeleton rows={4} />
        </div>
      }
    >
      <EventDetail params={props.params} />
    </Suspense>
  );
}
