import type { Metadata } from "next";
import { Suspense } from "react";

import { ActivateFlow } from "./activate-flow";

export const metadata: Metadata = { title: "Activate your account" };

export default function ActivatePage() {
  return (
    <Suspense>
      <ActivateFlow />
    </Suspense>
  );
}
