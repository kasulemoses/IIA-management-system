import type { Metadata } from "next";
import { Suspense } from "react";

import { Badge } from "@/components/ui/badge";
import { buttonClasses } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { serverFetch } from "@/lib/api/server";
import type { GoodStandingLetter, MembershipCard } from "@/lib/api/types";
import { requireMember } from "@/lib/auth/session";
import { formatDate } from "@/lib/format";

import { PageSkeleton } from "../../staff/page-skeleton";
import { MemberStatusBadge } from "../../staff/status-badges";
import { LetterRequest } from "./letter-request";

export const metadata: Metadata = { title: "Card & letters" };

const LETTER_STATUS = {
  pending_payment: { label: "Awaiting payment", tone: "warning" },
  issued: { label: "Issued", tone: "success" },
  cancelled: { label: "Cancelled", tone: "neutral" },
} as const;

async function CardContent() {
  await requireMember();
  const [card, letters] = await Promise.all([
    serverFetch<MembershipCard>("/portal/card"),
    serverFetch<GoodStandingLetter[]>("/portal/letters"),
  ]);
  return (
    <>
      <PageHeader title="Card & letters" description="Proof of your membership that anyone can check online." />
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="space-y-4">
          <div className="max-w-md overflow-hidden rounded-2xl bg-surface shadow-md ring-1 ring-border" aria-label="Membership card">
            <div className="bg-navy-800 px-5 py-3 text-white">
              <p className="text-sm font-semibold tracking-wide">IIA UGANDA</p>
              <p className="text-[11px] opacity-80">Member of The Institute of Internal Auditors</p>
            </div>
            <div className="space-y-1 px-5 py-4 text-sm">
              <p className="text-lg font-semibold">{card.full_name}</p>
              <p>Membership no: {card.membership_number ?? "pending from IIA Global"}</p>
              <p>Category: {card.category ?? "—"}</p>
              <p>Paid up to: {formatDate(card.paid_through)}</p>
              <p className="pt-1">
                <MemberStatusBadge status={card.status} label={card.status_label} />
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <a href="/api/v1/portal/card.pdf" target="_blank" rel="noreferrer" className={buttonClasses("primary")}>
              Download card (PDF)
            </a>
            <a href={card.verify_url} target="_blank" rel="noreferrer" className={buttonClasses("secondary")}>
              Open my check page
            </a>
          </div>
          <p className="text-sm text-fg-muted">
            The QR code on the PDF card opens a page that shows your name and current standing, so an employer or
            event organiser can check it is genuine.
            {!card.has_photo && " Ask the secretariat to add your photo to the card."}
          </p>
        </div>

        <Card>
          <CardTitle>Letters of good standing</CardTitle>
          <CardDescription>
            Confirms your subscription is paid and you follow the IIA Code of Ethics. Each letter carries a QR code
            for checking.
          </CardDescription>
          <div className="mt-4">
            <LetterRequest canRequest={card.good_standing} />
          </div>
          {letters.length > 0 && (
            <ul className="mt-6 divide-y divide-border">
              {letters.map((l) => (
                <li key={l.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                  <div>
                    <p className="font-medium">
                      {l.number} <Badge tone={LETTER_STATUS[l.status].tone}>{LETTER_STATUS[l.status].label}</Badge>
                    </p>
                    <p className="text-xs text-fg-muted">
                      {l.addressed_to ?? "To whom it may concern"}
                      {l.issued_at && ` · issued ${formatDate(l.issued_at)}`}
                    </p>
                  </div>
                  {l.status === "issued" ? (
                    <a href={`/api/v1/portal/letters/${l.id}/pdf`} target="_blank" rel="noreferrer" className="font-medium text-brand-700 hover:underline">
                      PDF
                    </a>
                  ) : l.status === "pending_payment" && l.invoice_id ? (
                    <a href={`/api/v1/portal/invoices/${l.invoice_id}/pdf`} target="_blank" rel="noreferrer" className="text-brand-700 hover:underline">
                      Invoice to pay
                    </a>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}

export default function CardPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <CardContent />
    </Suspense>
  );
}
