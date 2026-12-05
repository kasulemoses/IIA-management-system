import type { Metadata } from "next";
import { Suspense } from "react";

import { Alert } from "@/components/ui/alert";
import { Card, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/page-header";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { CertificateCheck } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

export const metadata: Metadata = { title: "Certificate check" };

function hours(value: string | null): string {
  if (!value || Number(value) === 0) return "";
  const n = Number(value);
  return `${n} CPD hour${n === 1 ? "" : "s"}`;
}

async function VerifyCertificateContent(props: PageProps<"/verify/certificate/[code]">) {
  const { code } = await props.params;
  let cert: CertificateCheck | null = null;
  try {
    cert = await apiFetch<CertificateCheck>(`/public/verify/certificates/${encodeURIComponent(code)}`, {
      cache: "no-store",
    });
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 404)) throw error;
  }
  return (
    <div className="mx-auto max-w-lg px-4 py-12">
      <Card>
        <CardTitle>Certificate of attendance check</CardTitle>
        <div className="mt-4">
          {!cert ? (
            <Alert tone="danger" title="Not recognised">
              This code does not match a certificate issued by IIA Uganda. The certificate may not be genuine.
            </Alert>
          ) : (
            <Alert tone="success" title="Genuine certificate">
              <p className="font-semibold">{cert.name}</p>
              <p>
                Attended {cert.event_title}, {cert.event_dates}
                {hours(cert.cpd_hours) && `, awarded ${hours(cert.cpd_hours)}`}.
              </p>
              <p className="mt-1">
                Certificate {cert.number}, issued {formatDate(cert.issued_on)}.
              </p>
            </Alert>
          )}
        </div>
      </Card>
    </div>
  );
}

export default function VerifyCertificatePage(props: PageProps<"/verify/certificate/[code]">) {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-lg px-4 py-12">
          <Skeleton rows={2} />
        </div>
      }
    >
      <VerifyCertificateContent {...props} />
    </Suspense>
  );
}
