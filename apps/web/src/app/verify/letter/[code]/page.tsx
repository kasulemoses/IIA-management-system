import type { Metadata } from "next";
import { Suspense } from "react";

import { Alert } from "@/components/ui/alert";
import { Card, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/page-header";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { LetterCheck } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

export const metadata: Metadata = { title: "Letter of good standing check" };

async function VerifyLetterContent(props: PageProps<"/verify/letter/[code]">) {
  const { code } = await props.params;
  let letter: LetterCheck | null = null;
  try {
    letter = await apiFetch<LetterCheck>(
      `/public/verify/letters/${encodeURIComponent(code)}`,
      { cache: "no-store" },
    );
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 404)) throw error;
  }
  return (
    <div className="mx-auto max-w-lg px-4 py-12">
      <Card>
        <CardTitle>Letter of good standing check</CardTitle>
        <div className="mt-4">
          {!letter ? (
            <Alert tone="danger" title="Not recognised">
              This code does not match a letter issued by IIA Uganda. The letter
              may not be genuine.
            </Alert>
          ) : letter.status === "cancelled" ? (
            <Alert
              tone="danger"
              title={`Letter ${letter.number} was cancelled`}
            >
              IIA Uganda has withdrawn this letter. Please contact the
              secretariat.
            </Alert>
          ) : (
            <Alert
              tone={letter.currently_valid ? "success" : "warning"}
              title={
                letter.currently_valid
                  ? "Genuine letter, member still in good standing"
                  : "Genuine letter, but no longer current"
              }
            >
              <p className="font-semibold">{letter.member_name}</p>
              <p>
                Letter {letter.number}, issued {formatDate(letter.issued_on)}
                {letter.valid_until &&
                  `; subscription was paid up to ${formatDate(letter.valid_until)}`}
                .
              </p>
              <p className="mt-1">
                Current standing: {letter.member_status_label}.
              </p>
            </Alert>
          )}
        </div>
      </Card>
    </div>
  );
}

export default function VerifyLetterPage(
  props: PageProps<"/verify/letter/[code]">,
) {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-lg px-4 py-12">
          <Skeleton rows={2} />
        </div>
      }
    >
      <VerifyLetterContent {...props} />
    </Suspense>
  );
}
