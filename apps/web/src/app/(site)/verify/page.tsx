import type { Metadata } from "next";

import { Card, CardDescription, CardTitle } from "@/components/ui/card";

import { NumberLookup } from "./number-lookup";

export const metadata: Metadata = {
  title: "Check a membership",
  description:
    "Check whether someone is a member of IIA Uganda in good standing.",
};

export default function VerifyPage() {
  return (
    <div className="mx-auto max-w-lg px-4 py-12">
      <Card>
        <CardTitle>Check a membership</CardTitle>
        <CardDescription>
          Enter a membership number, or scan the QR code on a membership card or
          letter of good standing.
        </CardDescription>
        <div className="mt-4">
          <NumberLookup />
        </div>
      </Card>
    </div>
  );
}
