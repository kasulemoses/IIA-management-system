"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { apiFetch } from "@/lib/api/client";
import type { EventRecord } from "@/lib/api/types";
import { errorMessage } from "@/lib/errors";
import { isoToKampalaLocal, kampalaLocalToIso } from "@/lib/format";

const TEXT = [
  "title", "theme", "summary", "description", "banner_url", "venue_name", "venue_address", "map_url", "online_url",
  "contact_name", "contact_email", "contact_phone", "accommodation_info", "accessibility_info", "terms",
] as const;
const DATES = ["starts_at", "ends_at", "registration_opens_at", "registration_closes_at"] as const;

export function EventForm({ event }: { event?: EventRecord }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body: Record<string, unknown> = {};
    for (const k of TEXT) body[k] = String(f.get(k) ?? "").trim() || null;
    for (const k of DATES) {
      const v = String(f.get(k) ?? "");
      body[k] = v ? kampalaLocalToIso(v) : null;
    }
    body.mode = f.get("mode");
    body.visibility = f.get("visibility");
    body.cpd_hours = String(f.get("cpd_hours") ?? "") || null;
    body.capacity = f.get("capacity") ? Number(f.get("capacity")) : null;
    if (!body.description) body.description = "";
    setPending(true);
    setError(null);
    try {
      const saved = await apiFetch<EventRecord>(event ? `/events/${event.id}` : "/events", {
        method: event ? "PATCH" : "POST",
        json: body,
      });
      window.scrollTo(0, 0);
      router.push(`/staff/events/${saved.id}`);
      router.refresh();
    } catch (err) {
      setError(errorMessage(err));
      setPending(false);
    }
  }

  const v = (k: keyof EventRecord) => (event?.[k] as string | null | undefined) ?? "";
  return (
    <form onSubmit={onSubmit} className="max-w-4xl space-y-6">
      {error && <Alert tone="danger">{error}</Alert>}
      <Card>
        <CardTitle>About the event</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <Field label="Title" htmlFor="title">
              <Input id="title" name="title" required minLength={3} defaultValue={v("title")} placeholder="Annual Internal Audit Conference 2027" />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Theme" htmlFor="theme">
              <Input id="theme" name="theme" defaultValue={v("theme")} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Short summary" htmlFor="summary" hint="Shown on the events list (one or two sentences).">
              <Input id="summary" name="summary" maxLength={500} defaultValue={v("summary")} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Description" htmlFor="description">
              <Textarea id="description" name="description" defaultValue={v("description")} className="min-h-40" />
            </Field>
          </div>
          <Field label="Banner image URL" htmlFor="banner_url" hint="Link to an image (https://…). Uploads come later.">
            <Input id="banner_url" name="banner_url" type="url" defaultValue={v("banner_url")} />
          </Field>
          <Field label="CPD hours" htmlFor="cpd_hours">
            <Input id="cpd_hours" name="cpd_hours" type="number" min="0" step="0.5" defaultValue={v("cpd_hours")} />
          </Field>
        </div>
      </Card>

      <Card>
        <CardTitle>When (Kampala time)</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Starts" htmlFor="starts_at">
            <Input id="starts_at" name="starts_at" type="datetime-local" required defaultValue={isoToKampalaLocal(event?.starts_at)} />
          </Field>
          <Field label="Ends" htmlFor="ends_at">
            <Input id="ends_at" name="ends_at" type="datetime-local" required defaultValue={isoToKampalaLocal(event?.ends_at)} />
          </Field>
          <Field label="Registration opens" htmlFor="registration_opens_at" hint="Empty: as soon as it's published.">
            <Input id="registration_opens_at" name="registration_opens_at" type="datetime-local" defaultValue={isoToKampalaLocal(event?.registration_opens_at)} />
          </Field>
          <Field label="Registration deadline" htmlFor="registration_closes_at" hint="Empty: until the event ends.">
            <Input id="registration_closes_at" name="registration_closes_at" type="datetime-local" defaultValue={isoToKampalaLocal(event?.registration_closes_at)} />
          </Field>
        </div>
      </Card>

      <Card>
        <CardTitle>Where</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Format" htmlFor="mode">
            <Select id="mode" name="mode" defaultValue={event?.mode ?? "in_person"}>
              <option value="in_person">In person</option>
              <option value="online">Online</option>
              <option value="hybrid">In person & online</option>
            </Select>
          </Field>
          <Field label="Capacity" htmlFor="capacity" hint="Total places. Empty = no limit.">
            <Input id="capacity" name="capacity" type="number" min="1" defaultValue={event?.capacity ?? ""} />
          </Field>
          <Field label="Venue" htmlFor="venue_name">
            <Input id="venue_name" name="venue_name" defaultValue={v("venue_name")} placeholder="Speke Resort Munyonyo" />
          </Field>
          <Field label="Map link" htmlFor="map_url">
            <Input id="map_url" name="map_url" type="url" defaultValue={v("map_url")} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Venue address" htmlFor="venue_address">
              <Textarea id="venue_address" name="venue_address" defaultValue={v("venue_address")} className="min-h-14" />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Online meeting link" htmlFor="online_url" hint="Never shown publicly; sent to registered attendees.">
              <Input id="online_url" name="online_url" type="url" defaultValue={v("online_url")} />
            </Field>
          </div>
        </div>
      </Card>

      <Card>
        <CardTitle>Visibility & information</CardTitle>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="Who can see it" htmlFor="visibility">
            <Select id="visibility" name="visibility" defaultValue={event?.visibility ?? "public"}>
              <option value="public">Public: listed on the events page</option>
              <option value="unlisted">Invitation only: people with the link</option>
            </Select>
          </Field>
          <div />
          <Field label="Contact person" htmlFor="contact_name">
            <Input id="contact_name" name="contact_name" defaultValue={v("contact_name")} />
          </Field>
          <Field label="Contact email" htmlFor="contact_email">
            <Input id="contact_email" name="contact_email" type="email" defaultValue={v("contact_email")} />
          </Field>
          <Field label="Contact phone" htmlFor="contact_phone">
            <Input id="contact_phone" name="contact_phone" defaultValue={v("contact_phone")} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Hotel / accommodation" htmlFor="accommodation_info">
              <Textarea id="accommodation_info" name="accommodation_info" defaultValue={v("accommodation_info")} className="min-h-14" />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Accessibility" htmlFor="accessibility_info">
              <Textarea id="accessibility_info" name="accessibility_info" defaultValue={v("accessibility_info")} className="min-h-14" />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Terms (cancellation, refunds…)" htmlFor="terms" hint="Registrants must accept these.">
              <Textarea id="terms" name="terms" defaultValue={v("terms") || (event ? "" : "There are no refunds. Contact the IIA Uganda secretariat for any changes.")} className="min-h-14" />
            </Field>
          </div>
        </div>
      </Card>
      <Button type="submit" disabled={pending}>
        {pending ? "Saving…" : event ? "Save changes" : "Create event (as draft)"}
      </Button>
    </form>
  );
}
