"use client";

import { useState, type FormEvent, type ReactNode } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { EmptyState } from "@/components/ui/page-header";
import { Table, Td, Th } from "@/components/ui/table";
import { useConfirm } from "@/components/ui/confirm";
import { apiFetch } from "@/lib/api/client";
import type { EventRecord } from "@/lib/api/types";
import { AUDIENCE_LABELS } from "@/lib/events";
import { formatDate, formatDayLong, formatTime, isoToKampalaLocal, kampalaLocalToIso } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { useMutation } from "../../use-mutation";

function Section({
  title,
  children,
  manage,
  addLabel,
  form,
}: {
  title: string;
  children: ReactNode;
  manage: boolean;
  addLabel: string;
  form: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <section>
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-lg font-semibold">{title}</h2>
        {manage && (
          <Button size="sm" variant="secondary" onClick={() => setOpen(!open)}>
            {open ? "Close" : addLabel}
          </Button>
        )}
      </div>
      {open && <Card className="mb-3">{form(() => setOpen(false))}</Card>}
      {children}
    </section>
  );
}

function useAdd(path: string) {
  const { run, pending, error } = useMutation();
  async function submit(event: FormEvent<HTMLFormElement>, toBody: (f: FormData) => unknown, done: () => void) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const ok = await run(async () => {
      await apiFetch(path, { method: "POST", json: toBody(new FormData(formEl)) });
      return true;
    });
    if (ok) {
      formEl.reset();
      done();
    }
  }
  return { submit, pending, error };
}

const s = (f: FormData, k: string) => String(f.get(k) ?? "").trim() || null;
const dt = (f: FormData, k: string) => (f.get(k) ? kampalaLocalToIso(String(f.get(k))) : null);

function RemoveButton({ path, label }: { path: string; label: string }) {
  const { run, pending, error } = useMutation();
  const { confirm } = useConfirm();
  return (
    <>
      {error && <span className="block text-xs text-danger-700">{error}</span>}
      <Button
        size="sm"
        variant="ghost"
        disabled={pending}
        onClick={async () => {
          const ok = await confirm({ title: `Remove ${label}?`, confirmLabel: "Remove", tone: "danger" });
          if (ok) void run(() => apiFetch(path, { method: "DELETE" }));
        }}
      >
        Remove
      </Button>
    </>
  );
}

// --- Tickets -------------------------------------------------------------------

export function TicketsSection({ event, manage }: { event: EventRecord; manage: boolean }) {
  const add = useAdd(`/events/${event.id}/ticket-types`);
  const toggle = useMutation();
  return (
    <Section
      title="Tickets"
      manage={manage}
      addLabel="Add ticket type"
      form={(close) => (
        <form
          className="space-y-3"
          onSubmit={(e) =>
            add.submit(
              e,
              (f) => ({
                name: s(f, "name"),
                description: s(f, "description"),
                audience: f.get("audience"),
                price: String(f.get("price") || "0"),
                capacity: f.get("capacity") ? Number(f.get("capacity")) : null,
                sales_start_at: dt(f, "sales_start_at"),
                sales_end_at: dt(f, "sales_end_at"),
              }),
              close,
            )
          }
        >
          {add.error && <Alert tone="danger">{add.error}</Alert>}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Name" htmlFor="t-name">
              <Input id="t-name" name="name" required minLength={2} placeholder="Member – early bird" />
            </Field>
            <Field label="Who can buy it" htmlFor="t-aud">
              <Select id="t-aud" name="audience" defaultValue="member">
                {Object.entries(AUDIENCE_LABELS).map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Price (UGX)" htmlFor="t-price">
              <Input id="t-price" name="price" type="number" min="0" step="1" required />
            </Field>
            <Field label="Limit (optional)" htmlFor="t-cap">
              <Input id="t-cap" name="capacity" type="number" min="1" />
            </Field>
            <Field label="On sale from (optional)" htmlFor="t-start">
              <Input id="t-start" name="sales_start_at" type="datetime-local" />
            </Field>
            <Field label="On sale until (early-bird end)" htmlFor="t-end">
              <Input id="t-end" name="sales_end_at" type="datetime-local" />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Description" htmlFor="t-desc">
                <Input id="t-desc" name="description" />
              </Field>
            </div>
          </div>
          <p className="text-xs text-fg-muted">
            Member tickets are only sold to members in good standing. Complimentary tickets can only be issued by staff.
          </p>
          <Button type="submit" size="sm" disabled={add.pending}>
            Add ticket type
          </Button>
        </form>
      )}
    >
      {toggle.error && <Alert tone="danger">{toggle.error}</Alert>}
      {event.ticket_types.length === 0 ? (
        <EmptyState title="No ticket types yet">Add at least one before publishing.</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Ticket</Th>
              <Th>For</Th>
              <Th className="text-right">Price</Th>
              <Th className="text-right">Sold</Th>
              <Th>Sales</Th>
              {manage && <Th><span className="sr-only">Actions</span></Th>}
            </tr>
          </thead>
          <tbody>
            {event.ticket_types.map((t) => (
              <tr key={t.id} className={t.is_active ? "" : "opacity-60"}>
                <Td>
                  <p className="font-medium">{t.name}</p>
                  {t.description && <p className="text-xs text-fg-muted">{t.description}</p>}
                </Td>
                <Td className="text-fg-muted">{AUDIENCE_LABELS[t.audience]}</Td>
                <Td className="whitespace-nowrap text-right">{Number(t.price) === 0 ? "Free" : formatMoney(t.price, t.currency)}</Td>
                <Td className="text-right">
                  {t.sold}
                  {t.capacity ? <span className="text-fg-muted"> / {t.capacity}</span> : null}
                </Td>
                <Td className="text-xs">
                  {!t.is_active ? (
                    <Badge>Inactive</Badge>
                  ) : t.on_sale ? (
                    <Badge tone="success">On sale</Badge>
                  ) : t.audience === "complimentary" ? (
                    <Badge>Staff only</Badge>
                  ) : (
                    <Badge tone="warning">Not on sale</Badge>
                  )}
                  {t.sales_end_at && <p className="mt-1 text-fg-muted">Until {formatDate(t.sales_end_at)}</p>}
                </Td>
                {manage && (
                  <Td className="text-right">
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={toggle.pending}
                      onClick={() =>
                        toggle.run(() =>
                          apiFetch(`/events/${event.id}/ticket-types/${t.id}`, { method: "PATCH", json: { is_active: !t.is_active } }),
                        )
                      }
                    >
                      {t.is_active ? "Deactivate" : "Activate"}
                    </Button>
                    {t.sold === 0 && <RemoveButton path={`/events/${event.id}/ticket-types/${t.id}`} label={t.name} />}
                  </Td>
                )}
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </Section>
  );
}

// --- Programme -----------------------------------------------------------------

export function ProgrammeSection({ event, manage }: { event: EventRecord; manage: boolean }) {
  const add = useAdd(`/events/${event.id}/sessions`);
  const defaultStart = isoToKampalaLocal(event.starts_at);
  return (
    <Section
      title="Programme"
      manage={manage}
      addLabel="Add session"
      form={(close) => (
        <form
          className="space-y-3"
          onSubmit={(e) =>
            add.submit(
              e,
              (f) => ({
                title: s(f, "title"),
                starts_at: dt(f, "starts_at"),
                ends_at: dt(f, "ends_at"),
                speakers: s(f, "speakers"),
                track: s(f, "track"),
                room: s(f, "room"),
                description: s(f, "description"),
                cpd_hours: s(f, "cpd_hours"),
              }),
              close,
            )
          }
        >
          {add.error && <Alert tone="danger">{add.error}</Alert>}
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <Field label="Title" htmlFor="s-title">
                <Input id="s-title" name="title" required minLength={2} />
              </Field>
            </div>
            <Field label="Starts" htmlFor="s-start">
              <Input id="s-start" name="starts_at" type="datetime-local" required defaultValue={defaultStart} />
            </Field>
            <Field label="Ends" htmlFor="s-end">
              <Input id="s-end" name="ends_at" type="datetime-local" required defaultValue={defaultStart} />
            </Field>
            <Field label="Speaker(s)" htmlFor="s-speakers">
              <Input id="s-speakers" name="speakers" />
            </Field>
            <Field label="Track / room" htmlFor="s-track">
              <Input id="s-track" name="track" />
            </Field>
            <Field label="CPD hours (this session)" htmlFor="s-cpd">
              <Input id="s-cpd" name="cpd_hours" type="number" min="0" step="0.5" />
            </Field>
            <Field label="Room" htmlFor="s-room">
              <Input id="s-room" name="room" />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Description" htmlFor="s-desc">
                <Textarea id="s-desc" name="description" className="min-h-14" />
              </Field>
            </div>
          </div>
          <Button type="submit" size="sm" disabled={add.pending}>
            Add session
          </Button>
        </form>
      )}
    >
      {event.sessions.length === 0 ? (
        <p className="text-sm text-fg-muted">No sessions yet.</p>
      ) : (
        <ul className="divide-y divide-border rounded-card border border-border bg-surface">
          {event.sessions.map((sess) => (
            <li key={sess.id} className="flex items-start justify-between gap-4 px-4 py-3 text-sm">
              <span className="flex gap-4">
                <span className="w-36 shrink-0 text-xs text-fg-muted">
                  {formatDayLong(sess.starts_at).split(",")[0]}
                  <br />
                  {formatTime(sess.starts_at)}–{formatTime(sess.ends_at)}
                </span>
                <span>
                  <span className="font-medium">{sess.title}</span>
                  {sess.speakers && <span className="block text-fg-muted">{sess.speakers}</span>}
                </span>
              </span>
              {manage && <RemoveButton path={`/events/${event.id}/sessions/${sess.id}`} label={sess.title} />}
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

// --- Speakers & sponsors ------------------------------------------------------------

export function SpeakersSection({ event, manage }: { event: EventRecord; manage: boolean }) {
  const add = useAdd(`/events/${event.id}/speakers`);
  return (
    <Section
      title="Speakers"
      manage={manage}
      addLabel="Add speaker"
      form={(close) => (
        <form
          className="space-y-3"
          onSubmit={(e) =>
            add.submit(
              e,
              (f) => ({
                name: s(f, "name"),
                role: s(f, "role"),
                organisation: s(f, "organisation"),
                bio: s(f, "bio"),
                photo_url: s(f, "photo_url"),
                position: event.speakers.length,
              }),
              close,
            )
          }
        >
          {add.error && <Alert tone="danger">{add.error}</Alert>}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Name" htmlFor="sp-name">
              <Input id="sp-name" name="name" required minLength={2} />
            </Field>
            <Field label="Role" htmlFor="sp-role">
              <Input id="sp-role" name="role" placeholder="Keynote speaker" />
            </Field>
            <Field label="Organisation" htmlFor="sp-org">
              <Input id="sp-org" name="organisation" />
            </Field>
            <Field label="Photo URL" htmlFor="sp-photo">
              <Input id="sp-photo" name="photo_url" type="url" />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Short bio" htmlFor="sp-bio">
                <Textarea id="sp-bio" name="bio" className="min-h-14" />
              </Field>
            </div>
          </div>
          <Button type="submit" size="sm" disabled={add.pending}>
            Add speaker
          </Button>
        </form>
      )}
    >
      {event.speakers.length === 0 ? (
        <p className="text-sm text-fg-muted">No speakers yet.</p>
      ) : (
        <ul className="grid gap-2 sm:grid-cols-2">
          {event.speakers.map((sp) => (
            <li key={sp.id} className="flex items-start justify-between gap-2 rounded-card border border-border bg-surface p-3 text-sm">
              <span>
                <span className="font-medium">{sp.name}</span>
                <span className="block text-xs text-fg-muted">{[sp.role, sp.organisation].filter(Boolean).join(", ")}</span>
              </span>
              {manage && <RemoveButton path={`/events/${event.id}/speakers/${sp.id}`} label={sp.name} />}
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

export function SponsorsSection({ event, manage }: { event: EventRecord; manage: boolean }) {
  const add = useAdd(`/events/${event.id}/sponsors`);
  return (
    <Section
      title="Sponsors & exhibitors"
      manage={manage}
      addLabel="Add sponsor"
      form={(close) => (
        <form
          className="space-y-3"
          onSubmit={(e) =>
            add.submit(
              e,
              (f) => ({
                name: s(f, "name"),
                tier: s(f, "tier"),
                logo_url: s(f, "logo_url"),
                website: s(f, "website"),
                position: event.sponsors.length,
              }),
              close,
            )
          }
        >
          {add.error && <Alert tone="danger">{add.error}</Alert>}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Name" htmlFor="so-name">
              <Input id="so-name" name="name" required minLength={2} />
            </Field>
            <Field label="Level" htmlFor="so-tier">
              <Input id="so-tier" name="tier" placeholder="Platinum, Gold, Exhibitor…" />
            </Field>
            <Field label="Logo URL" htmlFor="so-logo">
              <Input id="so-logo" name="logo_url" type="url" />
            </Field>
            <Field label="Website" htmlFor="so-web">
              <Input id="so-web" name="website" type="url" />
            </Field>
          </div>
          <Button type="submit" size="sm" disabled={add.pending}>
            Add sponsor
          </Button>
        </form>
      )}
    >
      {event.sponsors.length === 0 ? (
        <p className="text-sm text-fg-muted">No sponsors yet.</p>
      ) : (
        <ul className="flex flex-wrap gap-2">
          {event.sponsors.map((so) => (
            <li key={so.id} className="flex items-center gap-2 rounded-card border border-border bg-surface px-3 py-2 text-sm">
              <span className="font-medium">{so.name}</span>
              {so.tier && <Badge>{so.tier}</Badge>}
              {manage && <RemoveButton path={`/events/${event.id}/sponsors/${so.id}`} label={so.name} />}
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
