import type { Metadata } from "next";
import { Suspense } from "react";
import Link from "next/link";

import { Alert } from "@/components/ui/alert";
import { Card, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/page-header";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { Verification } from "@/lib/api/types";

import { VerificationResult } from "../verification-result";

export const metadata: Metadata = { title: "Membership check" };

async function VerifyCodeContent(props: PageProps<"/verify/[code]">) {
  const { code } = await props.params;
  let result: Verification | null = null;
  try {
    result = await apiFetch<Verification>(
      `/public/verify/${encodeURIComponent(code)}`,
      { cache: "no-store" },
    );
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 404)) throw error;
  }
  return (
    <div className="mx-auto max-w-lg px-4 py-12">
      <Card>
        <CardTitle>IIA Uganda membership check</CardTitle>
        <div className="mt-4">
          {result ? (
            <VerificationResult v={result} />
          ) : (
            <Alert tone="danger" title="Not recognised">
              This code does not match any IIA Uganda member. The card may not
              be genuine.
            </Alert>
          )}
        </div>
        <p className="mt-4 text-sm">
          <Link href="/verify" className="text-brand-700 hover:underline">
            Check by membership number
          </Link>
        </p>
      </Card>
    </div>
  );
}

export default function VerifyCodePage(props: PageProps<"/verify/[code]">) {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-lg px-4 py-12">
          <Skeleton rows={2} />
        </div>
      }
    >
      <VerifyCodeContent {...props} />
    </Suspense>
  );
}
