"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

import { Alert } from "@/components/ui/alert";
import { saveApplicationToken } from "@/lib/applications";

/** Landing page for the emailed link: keep the secret in this browser, then open the form. */
function Resume() {
  const token = useSearchParams().get("token");
  useEffect(() => {
    if (!token) return;
    saveApplicationToken(token);
    window.location.replace("/apply/form");
  }, [token]);
  return (
    <div className="mx-auto max-w-md px-4 py-16">
      {token ? (
        <p className="text-center text-fg-muted">Opening your application…</p>
      ) : (
        <Alert tone="danger">This link is incomplete. Please use the link from your email.</Alert>
      )}
    </div>
  );
}

export default function ResumePage() {
  return (
    <Suspense>
      <Resume />
    </Suspense>
  );
}
