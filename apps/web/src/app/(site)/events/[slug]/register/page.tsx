import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Alert } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/page-header";
import { formatDateRange } from "@/lib/format";

import { eventMetadata, loadPublicEvent } from "@/lib/public-events";
import { RegistrationForm } from "./registration-form";


export async function generateMetadata(props: PageProps<"/events/[slug]/register">): Promise<Metadata> {
  const { slug } = await props.params;
  const meta = await eventMetadata(slug);
  return { ...meta, title: `Register: ${String(meta.title ?? "Event")}` };
}

async function RegisterContent({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const event = await loadPublicEvent(slug);
  return (
    <>
      <p className="text-sm">
        <Link href={`/events/${event.slug}`} className="text-brand-700 hover:underline">
          ← {event.title}
        </Link>
      </p>
      <h1 className="mt-2 text-2xl font-semibold">Register for {event.title}</h1>
      <p className="mt-1 text-sm text-fg-muted">
        {formatDateRange(event.starts_at, event.ends_at)} · {event.venue_name ?? "Online"}
      </p>
      <div className="mt-6">
        {event.registration_open ? (
          <RegistrationForm event={event} />
        ) : (
          <Alert tone="warning">{event.registration_closed_reason ?? "Registration is closed."}</Alert>
        )}
      </div>
    </>
  );
}

export default function RegisterPage(props: PageProps<"/events/[slug]/register">) {
  return (
    <div className="mx-auto max-w-3xl px-6 py-10">
      <Suspense fallback={<Skeleton rows={5} />}>
        <RegisterContent params={props.params} />
      </Suspense>
    </div>
  );
}
